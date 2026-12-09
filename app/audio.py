"""Inspección, validación y conversión de audio con FFmpeg/FFprobe.

No se confía en la extensión ni en el ``Content-Type`` declarado por el
navegador: FFprobe analiza el contenido real y FFmpeg intenta decodificarlo.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

from .config import Settings
from .errors import (
    AudioConversionError,
    AudioTooLongError,
    EmptyFileError,
    InvalidAudioError,
    MediaToolsUnavailableError,
    NoSpeechDetectedError,
    ProcessingTimeoutError,
)

logger = logging.getLogger(__name__)

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_TARGET_RATE = 16_000
_TARGET_CHANNELS = 1
_TARGET_SAMPLE_WIDTH = 2  # PCM signed 16-bit


@dataclass(frozen=True, slots=True)
class AudioInfo:
    """Metadatos del audio tal como lo ve FFprobe."""

    duration_seconds: float
    codec: str | None
    sample_rate: int | None
    channels: int | None
    format_name: str | None


@dataclass(frozen=True, slots=True)
class PreparedAudio:
    """Resultado de validar y normalizar un archivo para Whisper."""

    source_info: AudioInfo
    duration_seconds: float
    sample_rate: int
    channels: int


def find_tool(binary: str) -> str | None:
    """Devuelve la ruta ejecutable de una herramienta o ``None``."""
    if not binary:
        return None
    candidate = Path(binary)
    if candidate.is_file():
        return str(candidate)
    return shutil.which(binary)


def tools_status(settings: Settings) -> tuple[bool, bool]:
    return (
        find_tool(settings.ffmpeg_binary) is not None,
        find_tool(settings.ffprobe_binary) is not None,
    )


def _require_tool(binary: str, label: str) -> str:
    resolved = find_tool(binary)
    if not resolved:
        raise MediaToolsUnavailableError(label)
    return resolved


def _run_command(
    command: list[str], timeout_seconds: int, operation: str
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
            creationflags=_CREATE_NO_WINDOW,
        )
    except FileNotFoundError as exc:
        raise MediaToolsUnavailableError() from exc
    except subprocess.TimeoutExpired as exc:
        raise ProcessingTimeoutError(operation) from exc
    except OSError as exc:
        logger.exception("No se pudo ejecutar la herramienta de audio")
        raise MediaToolsUnavailableError() from exc


def _as_positive_float(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _as_positive_int(value: object) -> int | None:
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def probe_audio(path: Path, settings: Settings) -> AudioInfo:
    """Valida que el archivo tenga al menos una pista de audio legible."""
    if path.stat().st_size == 0:
        raise EmptyFileError()

    ffprobe = _require_tool(settings.ffprobe_binary, "FFprobe")
    command = [
        ffprobe,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        "-select_streams",
        "a:0",
        str(path),
    ]
    completed = _run_command(
        command, settings.ffprobe_timeout_seconds, "lectura del audio"
    )
    if completed.returncode != 0:
        logger.info("FFprobe rechazó el archivo: %s", completed.stderr.strip()[:1000])
        raise InvalidAudioError()

    try:
        payload = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError as exc:
        logger.warning("FFprobe devolvió un JSON no válido: %s", exc)
        raise InvalidAudioError() from exc

    streams = payload.get("streams") or []
    if not streams:
        raise InvalidAudioError("El archivo no contiene ninguna pista de audio.")

    stream = streams[0]
    format_info = payload.get("format") or {}
    duration = _as_positive_float(stream.get("duration")) or _as_positive_float(
        format_info.get("duration")
    )

    if duration is not None and duration > settings.max_audio_seconds:
        raise AudioTooLongError(settings.max_audio_seconds)

    return AudioInfo(
        duration_seconds=duration or 0.0,
        codec=stream.get("codec_name"),
        sample_rate=_as_positive_int(stream.get("sample_rate")),
        channels=_as_positive_int(stream.get("channels")),
        format_name=format_info.get("format_name"),
    )


def convert_to_wav(source: Path, destination: Path, settings: Settings) -> None:
    """Convierte cualquier audio legible a WAV mono, 16 kHz, PCM 16 bits."""
    if source.stat().st_size == 0:
        raise EmptyFileError()

    ffmpeg = _require_tool(settings.ffmpeg_binary, "FFmpeg")
    command = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(source),
        "-map",
        "0:a:0",
        "-vn",
        "-ac",
        str(_TARGET_CHANNELS),
        "-ar",
        str(_TARGET_RATE),
        "-c:a",
        "pcm_s16le",
        "-map_metadata",
        "-1",
        str(destination),
    ]
    completed = _run_command(
        command, settings.ffmpeg_timeout_seconds, "conversión del audio"
    )
    if completed.returncode != 0 or not destination.is_file() or destination.stat().st_size == 0:
        logger.warning("FFmpeg no pudo convertir el audio: %s", completed.stderr.strip()[:2000])
        destination.unlink(missing_ok=True)
        raise AudioConversionError()


def inspect_wav(path: Path, settings: Settings) -> tuple[float, int, int, int]:
    """Valida el WAV generado y devuelve duración, frecuencia, canales y bits."""
    try:
        with wave.open(str(path), "rb") as wav_file:
            channels = wav_file.getnchannels()
            sample_rate = wav_file.getframerate()
            sample_width = wav_file.getsampwidth()
            frames = wav_file.getnframes()
    except (wave.Error, EOFError, OSError) as exc:
        logger.warning("El WAV convertido no se pudo leer: %s", exc)
        raise AudioConversionError() from exc

    if frames <= 0 or sample_rate <= 0:
        raise EmptyFileError()
    if (channels, sample_rate, sample_width) != (
        _TARGET_CHANNELS,
        _TARGET_RATE,
        _TARGET_SAMPLE_WIDTH,
    ):
        logger.error(
            "FFmpeg generó un WAV inesperado: canales=%s rate=%s bits=%s",
            channels,
            sample_rate,
            sample_width * 8,
        )
        raise AudioConversionError()

    duration = frames / sample_rate
    if duration > settings.max_audio_seconds:
        raise AudioTooLongError(settings.max_audio_seconds)
    return duration, sample_rate, channels, sample_width


def is_digitally_silent(path: Path) -> bool:
    """Detecta silencio digital exacto para dar un error útil sin cargar el modelo."""
    try:
        with wave.open(str(path), "rb") as wav_file:
            sample_width = wav_file.getsampwidth()
            while True:
                chunk = wav_file.readframes(65_536)
                if not chunk:
                    return True
                if sample_width == 1:
                    if any(byte != 128 for byte in chunk):
                        return False
                elif any(chunk):
                    return False
    except (wave.Error, EOFError, OSError):
        # Si no se puede inspeccionar, se deja que Whisper intente transcribir.
        return False


def prepare_audio(source: Path, destination: Path, settings: Settings) -> PreparedAudio:
    """Valida, convierte y comprueba el audio antes de invocar a Whisper."""
    source_info = probe_audio(source, settings)
    convert_to_wav(source, destination, settings)
    duration, sample_rate, channels, _ = inspect_wav(destination, settings)

    if is_digitally_silent(destination):
        raise NoSpeechDetectedError()

    return PreparedAudio(
        source_info=source_info,
        duration_seconds=duration,
        sample_rate=sample_rate,
        channels=channels,
    )
