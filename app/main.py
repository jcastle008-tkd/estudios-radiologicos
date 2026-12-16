"""API FastAPI y servicio de la interfaz web."""

from __future__ import annotations

import logging
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from .audio import prepare_audio, tools_status
from .config import (
    APP_NAME,
    APP_VERSION,
    LANGUAGE_LABELS,
    Settings,
    get_settings,
)
from .errors import AppError, EmptyFileError, FileTooLargeError, InvalidLanguageError
from .transcriber import WhisperTranscriber

logger = logging.getLogger(__name__)

_CHUNK_SIZE = 1024 * 1024
_MULTIPART_OVERHEAD = 1024 * 1024
_CSP = (
    "default-src 'self'; "
    "img-src 'self' data:; "
    "style-src 'self'; "
    "script-src 'self'; "
    "connect-src 'self'; "
    "font-src 'self'; "
    "base-uri 'none'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)


def create_app(
    settings: Settings | None = None,
    transcriber: Any | None = None,
) -> FastAPI:
    """Fábrica de la aplicación. Permite inyectar dobles en las pruebas."""
    settings = settings or get_settings()
    whisper = transcriber or WhisperTranscriber(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if settings.preload_model:
            try:
                await run_in_threadpool(whisper.load)
                logger.info("Modelo precargado al iniciar la aplicación")
            except Exception:  # noqa: BLE001 - la app debe seguir arrancando
                logger.exception("No se pudo precargar el modelo; se reintentará al transcribir")
        yield

    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        description=(
            "Transcripción local de audios (WhatsApp, OGG/Opus, M4A y otros) "
            "con Whisper y FFmpeg."
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.transcriber = whisper

    if not settings.static_dir.is_dir():
        raise RuntimeError(f"No se encuentra el directorio static/: {settings.static_dir}")
    app.mount("/static", StaticFiles(directory=str(settings.static_dir)), name="static")

    @app.middleware("http")
    async def security_and_size_headers(request: Request, call_next):
        # Se rechaza pronto un cuerpo declarado desproporcionado. El límite
        # definitivo se aplica igualmente al leer el archivo por streaming.
        if request.method == "POST" and request.url.path == "/api/transcribe":
            raw_length = request.headers.get("content-length")
            if raw_length:
                try:
                    declared_length = int(raw_length)
                except ValueError:
                    declared_length = 0
                if declared_length > settings.max_upload_bytes + _MULTIPART_OVERHEAD:
                    error = FileTooLargeError(settings.max_upload_mb)
                    return JSONResponse(
                        status_code=error.status_code, content=error.to_payload()
                    )

        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=()"
        )
        if request.url.path not in {"/docs", "/docs/oauth2-redirect", "/openapi.json"}:
            response.headers["Content-Security-Policy"] = _CSP
        if request.url.path == "/" or request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError):
        logger.info("Error controlado [%s]: %s", exc.code, exc.message)
        return JSONResponse(status_code=exc.status_code, content=exc.to_payload())

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError):
        logger.info("Solicitud inválida: %s", exc.errors())
        return JSONResponse(
            status_code=422,
            content={
                "detail": (
                    "La solicitud no es válida. Adjunta un archivo de audio y "
                    "selecciona un idioma admitido."
                ),
                "code": "solicitud_invalida",
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception):
        logger.exception("Error no controlado en %s", request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "detail": "Ocurrió un error inesperado en el servidor.",
                "code": "error_interno",
                "hint": "Revisa la consola del servidor o vuelve a intentarlo.",
            },
        )

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(settings.static_dir / "index.html", media_type="text/html")

    @app.get("/api/config")
    async def api_config() -> dict[str, Any]:
        ffmpeg_ok, ffprobe_ok = tools_status(settings)
        return {
            "max_upload_mb": settings.max_upload_mb,
            "max_audio_minutes": settings.max_audio_minutes,
            "model": settings.model_name,
            "default_language": settings.default_language,
            "languages": settings.language_options,
            "ffmpeg_ready": ffmpeg_ok and ffprobe_ok,
        }

    @app.get("/api/health")
    async def api_health() -> dict[str, Any]:
        ffmpeg_ok, ffprobe_ok = tools_status(settings)
        glossary = getattr(whisper, "glossary", None)
        return {
            "status": "ok" if ffmpeg_ok and ffprobe_ok else "degraded",
            "ffmpeg": ffmpeg_ok,
            "ffprobe": ffprobe_ok,
            "transcriber": {
                "loaded": bool(getattr(whisper, "loaded", False)),
                "model": settings.model_name,
                "device": settings.device,
            },
            "glossary": {
                "terms": getattr(glossary, "term_count", 0),
                "prompt_chars": len(getattr(glossary, "prompt", "") or ""),
                "hotwords_chars": len(getattr(glossary, "hotwords", "") or ""),
                "loaded": glossary is not None and getattr(glossary, "error", None) is None,
            },
        }

    @app.post("/api/transcribe")
    async def api_transcribe(
        request: Request,
        file: UploadFile = File(...),
        language: str = Form(default=settings.default_language),
    ) -> dict[str, Any]:
        selected_language = language.strip().lower()
        if selected_language not in LANGUAGE_LABELS:
            raise InvalidLanguageError(selected_language)

        started = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="estudios-radiologicos-") as temp_dir:
            source = Path(temp_dir) / "entrada.bin"
            wav_path = Path(temp_dir) / "audio.wav"
            try:
                await _save_upload(file, source, settings)
                prepared = await run_in_threadpool(
                    prepare_audio, source, wav_path, settings
                )
                result = await run_in_threadpool(
                    whisper.transcribe,
                    wav_path,
                    selected_language,
                    prepared.duration_seconds,
                )
            finally:
                await file.close()

        return {
            "text": result.text,
            "language": result.language,
            "language_label": LANGUAGE_LABELS.get(result.language, result.language),
            "language_probability": result.language_probability,
            "duration_seconds": round(prepared.duration_seconds, 2),
            "processing_seconds": round(time.perf_counter() - started, 2),
            "model": result.model_name,
            "segments": [
                {"start": segment.start, "end": segment.end, "text": segment.text}
                for segment in result.segments
            ],
        }

    return app


async def _save_upload(upload: UploadFile, destination: Path, settings: Settings) -> None:
    """Guarda el archivo por bloques, sin confiar en su nombre ni en su MIME."""
    total = 0
    with destination.open("wb") as output:
        while True:
            chunk = await upload.read(_CHUNK_SIZE)
            if not chunk:
                break
            total += len(chunk)
            if total > settings.max_upload_bytes:
                raise FileTooLargeError(settings.max_upload_mb)
            output.write(chunk)

    if total == 0:
        raise EmptyFileError()


app = create_app()
