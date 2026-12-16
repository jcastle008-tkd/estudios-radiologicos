"""Configuración de la aplicación, leída desde variables de entorno.

El proyecto mantiene deliberadamente una sola capa de configuración: un
``Settings`` inmutable construido al arrancar. Así se evita un sistema de
configuración dinámica que no aporta nada a este alcance.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

APP_NAME = "Estudios Radiológicos"
APP_VERSION = "1.0.0"

SUPPORTED_MODELS = (
    "tiny",
    "base",
    "small",
    "medium",
    "large-v3",
    "large-v3-turbo",
)

LANGUAGE_LABELS: dict[str, str] = {
    "auto": "Detección automática",
    "es": "Español",
    "en": "Inglés",
    "pt": "Portugués",
    "fr": "Francés",
    "de": "Alemán",
    "it": "Italiano",
    "ca": "Catalán",
    "gl": "Gallego",
    "eu": "Euskera",
    "nl": "Neerlandés",
    "pl": "Polaco",
    "ru": "Ruso",
    "uk": "Ucraniano",
    "tr": "Turco",
    "ar": "Árabe",
    "hi": "Hindi",
    "zh": "Chino",
    "ja": "Japonés",
    "ko": "Coreano",
}

# Prompt de respaldo si terminology.json falta o no se puede cargar.
DEFAULT_INITIAL_PROMPT = (
    "Transcripción de una consulta médica en español sobre mamografía y "
    "radiología. Vocabulario: mamografía, mastografía, tomosíntesis, ecografía "
    "mamaria, resonancia magnética, biopsia estereotáctica, BI-RADS 0 a 5, 4A, "
    "4B, 4C, microcalcificaciones, nódulo, masa, distorsión arquitectural, "
    "asimetría focal, carcinoma ductal in situ, carcinoma invasivo, receptores "
    "de estrógeno y progesterona, HER2, ganglio centinela, cuadrantectomía, "
    "mastectomía, radioterapia, quimioterapia, tamoxifeno, letrozol, tejido "
    "fibroglandular, implantes mamarios, adenopatía, metástasis, cribado, "
    "cáncer de mama, fibroadenoma, quiste, papiloma, proyección craneocaudal y "
    "mediolateral oblicua."
)

_MB = 1024 * 1024


def _env(name: str, default: str) -> str:
    value = os.getenv(name)
    if value is None:
        return default
    value = value.strip()
    return value or default


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} debe ser un número entero, no {raw!r}.") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} debe estar entre {minimum} y {maximum}.")
    return value


def _env_float(name: str, default: float, minimum: float, maximum: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} debe ser un número, no {raw!r}.") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} debe estar entre {minimum} y {maximum}.")
    return value


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "si", "sí", "on"}


def _resolve_path(raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else (BASE_DIR / path).resolve()


@dataclass(frozen=True, slots=True)
class Settings:
    """Parámetros efectivos de una instancia de la aplicación."""

    base_dir: Path = BASE_DIR
    static_dir: Path = BASE_DIR / "static"
    model_dir: Path = BASE_DIR / "models"
    glossary_file: Path = BASE_DIR / "terminology.json"

    max_upload_bytes: int = 100 * _MB
    max_audio_seconds: float = 30 * 60
    ffmpeg_binary: str = "ffmpeg"
    ffprobe_binary: str = "ffprobe"
    ffmpeg_timeout_seconds: int = 300
    ffprobe_timeout_seconds: int = 30

    model_name: str = "small"
    device: str = "cpu"
    compute_type: str = "int8"
    cpu_threads: int = 0
    beam_size: int = 5
    preload_model: bool = False
    # None = usar el prompt y las hotwords generados desde terminology.json.
    # Una cadena no vacía los sustituye; una cadena vacía los desactiva.
    initial_prompt: str | None = None
    hotwords: str | None = None

    default_language: str = "es"

    def __post_init__(self) -> None:
        if not 1 <= self.max_upload_bytes <= 2048 * _MB:
            raise ValueError("El límite de subida debe estar entre 1 byte y 2048 MB.")
        if not 1 <= self.max_audio_seconds <= 4 * 60 * 60:
            raise ValueError("El límite de duración debe estar entre 1 segundo y 4 horas.")
        if self.model_name not in SUPPORTED_MODELS:
            raise ValueError(
                f"WHISPER_MODEL no válido: {self.model_name!r}. "
                f"Opciones: {', '.join(SUPPORTED_MODELS)}."
            )
        if self.device not in {"cpu", "cuda", "auto"}:
            raise ValueError("WHISPER_DEVICE debe ser cpu, cuda o auto.")
        if self.compute_type not in {
            "int8",
            "int8_float16",
            "float16",
            "bfloat16",
            "float32",
            "auto",
        }:
            raise ValueError(
                "WHISPER_COMPUTE_TYPE no válido. Usa int8, int8_float16, "
                "float16, bfloat16, float32 o auto."
            )
        if not 0 <= self.cpu_threads <= 128:
            raise ValueError("WHISPER_CPU_THREADS debe estar entre 0 y 128.")
        if not 1 <= self.beam_size <= 10:
            raise ValueError("WHISPER_BEAM_SIZE debe estar entre 1 y 10.")
        if self.default_language not in LANGUAGE_LABELS:
            raise ValueError("DEFAULT_LANGUAGE no es un idioma admitido.")

    @property
    def max_upload_mb(self) -> int:
        return max(1, round(self.max_upload_bytes / _MB))

    @property
    def max_audio_minutes(self) -> float:
        return round(self.max_audio_seconds / 60, 1)

    @property
    def language_options(self) -> list[dict[str, str]]:
        return [
            {"code": code, "label": label} for code, label in LANGUAGE_LABELS.items()
        ]

    @classmethod
    def from_env(cls) -> "Settings":
        upload_mb = _env_int("MAX_UPLOAD_MB", 100, 1, 2048)
        audio_minutes = _env_float("MAX_AUDIO_MINUTES", 30.0, 0.1, 240.0)
        prompt_env = os.getenv("WHISPER_INITIAL_PROMPT")
        initial_prompt = None if prompt_env is None else prompt_env.strip()
        hotwords_env = os.getenv("WHISPER_HOTWORDS")
        hotwords = None if hotwords_env is None else hotwords_env.strip()

        return cls(
            static_dir=BASE_DIR / "static",
            model_dir=_resolve_path(_env("WHISPER_MODEL_DIR", "models")),
            glossary_file=_resolve_path(_env("GLOSSARY_FILE", "terminology.json")),
            max_upload_bytes=upload_mb * _MB,
            max_audio_seconds=audio_minutes * 60,
            ffmpeg_binary=_env("FFMPEG_BINARY", "ffmpeg"),
            ffprobe_binary=_env("FFPROBE_BINARY", "ffprobe"),
            ffmpeg_timeout_seconds=_env_int("FFMPEG_TIMEOUT_SECONDS", 300, 10, 3600),
            ffprobe_timeout_seconds=_env_int("FFPROBE_TIMEOUT_SECONDS", 30, 5, 300),
            model_name=_env("WHISPER_MODEL", "small").lower(),
            device=_env("WHISPER_DEVICE", "cpu").lower(),
            compute_type=_env("WHISPER_COMPUTE_TYPE", "int8").lower(),
            cpu_threads=_env_int("WHISPER_CPU_THREADS", 0, 0, 128),
            beam_size=_env_int("WHISPER_BEAM_SIZE", 5, 1, 10),
            preload_model=_env_bool("WHISPER_PRELOAD", False),
            initial_prompt=initial_prompt,
            hotwords=hotwords,
            default_language=_env("DEFAULT_LANGUAGE", "es").lower(),
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env()
