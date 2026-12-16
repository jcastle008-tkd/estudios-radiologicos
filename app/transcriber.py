"""Envoltorio mínimo sobre faster-whisper.

El modelo se carga de forma perezosa y se serializa su uso. Whisper es intensivo
en CPU/RAM y esta aplicación está pensada para un único usuario o un equipo
pequeño; no se intenta paralelizar la inferencia.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import LANGUAGE_LABELS, Settings
from .errors import (
    InvalidLanguageError,
    ModelUnavailableError,
    NoSpeechDetectedError,
    TranscriptionFailedError,
)
from .glossary import Glossary

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class TranscriptSegment:
    start: float
    end: float
    text: str


@dataclass(frozen=True, slots=True)
class TranscriptionResult:
    text: str
    language: str
    language_probability: float | None
    duration_seconds: float
    segments: tuple[TranscriptSegment, ...]
    model_name: str
    processing_seconds: float


class WhisperTranscriber:
    """Carga ``faster-whisper`` una sola vez y transcribe WAV de 16 kHz."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.glossary = Glossary.load(settings.glossary_file)
        self._model: Any | None = None
        self._model_lock = threading.Lock()
        self._inference_lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def status(self) -> dict[str, Any]:
        return {
            "loaded": self.loaded,
            "model": self.settings.model_name,
            "device": self.settings.device,
            "compute_type": self.settings.compute_type,
            "glossary": {
                "terms": self.glossary.term_count,
                "prompt_chars": len(self.glossary.prompt),
                "hotwords_chars": len(self.glossary.hotwords),
                "loaded": self.glossary.error is None,
            },
        }

    def load(self) -> Any:
        """Carga el modelo desde disco o lo descarga la primera vez."""
        if self._model is not None:
            return self._model

        with self._model_lock:
            if self._model is not None:
                return self._model

            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                logger.exception("faster-whisper no está instalado")
                raise ModelUnavailableError(
                    self.settings.model_name,
                    detail="faster-whisper no está instalado. Ejecuta pip install -r requirements.txt.",
                ) from exc

            self.settings.model_dir.mkdir(parents=True, exist_ok=True)
            logger.info(
                "Cargando Whisper %s (device=%s, compute_type=%s, modelos=%s)",
                self.settings.model_name,
                self.settings.device,
                self.settings.compute_type,
                self.settings.model_dir,
            )
            try:
                model = WhisperModel(
                    self.settings.model_name,
                    device=self.settings.device,
                    compute_type=self.settings.compute_type,
                    cpu_threads=self.settings.cpu_threads,
                    num_workers=1,
                    download_root=str(self.settings.model_dir),
                )
            except Exception as exc:  # noqa: BLE001 - se traduce a un error de dominio
                logger.exception("No se pudo cargar el modelo Whisper")
                raise ModelUnavailableError(self.settings.model_name) from exc

            self._model = model
            logger.info("Modelo Whisper cargado correctamente")
            return model

    def transcribe(
        self,
        wav_path: Path,
        language: str = "es",
        duration_seconds: float | None = None,
    ) -> TranscriptionResult:
        if language not in LANGUAGE_LABELS:
            raise InvalidLanguageError(language)

        model = self.load()
        initial_prompt = None
        hotwords = None
        # El prompt clínico está redactado en español. No se impone en otros
        # idiomas ni en detección automática para no sesgar la detección.
        if language == "es":
            if self.settings.initial_prompt is not None:
                initial_prompt = self.settings.initial_prompt.strip() or None
            else:
                initial_prompt = self.glossary.prompt.strip() or None

            if self.settings.hotwords is not None:
                hotwords = self.settings.hotwords.strip() or None
            else:
                hotwords = self.glossary.hotwords.strip() or None
        elif self.settings.hotwords is not None:
            # Las hotwords personalizadas se aplican en cualquier idioma; las
            # del glosario fijo son vocabulario español y solo se usan en es.
            hotwords = self.settings.hotwords.strip() or None

        options: dict[str, Any] = {
            "language": None if language == "auto" else language,
            "task": "transcribe",
            "beam_size": self.settings.beam_size,
            "temperature": 0.0,
            "condition_on_previous_text": False,
            "vad_filter": True,
            "vad_parameters": {
                "min_silence_duration_ms": 500,
                "speech_pad_ms": 200,
            },
            "without_timestamps": False,
            "word_timestamps": False,
        }
        if initial_prompt:
            options["initial_prompt"] = initial_prompt
        if hotwords:
            options["hotwords"] = hotwords

        started = time.perf_counter()
        try:
            with self._inference_lock:
                raw_segments, info = model.transcribe(str(wav_path), **options)
                consumed = list(raw_segments)
        except Exception as exc:  # noqa: BLE001 - se traduce a un error de dominio
            logger.exception("Falló la transcripción con Whisper")
            raise TranscriptionFailedError() from exc

        segments: list[TranscriptSegment] = []
        for segment in consumed:
            text = _normalize(segment.text)
            if text:
                segments.append(
                    TranscriptSegment(
                        start=round(float(segment.start), 2),
                        end=round(float(segment.end), 2),
                        text=text,
                    )
                )

        full_text = " ".join(segment.text for segment in segments).strip()
        if not full_text or not any(char.isalnum() for char in full_text):
            raise NoSpeechDetectedError()

        detected_language = getattr(info, "language", None) or (
            language if language != "auto" else "es"
        )
        probability = getattr(info, "language_probability", None)
        info_duration = getattr(info, "duration", None)
        effective_duration = (
            float(info_duration)
            if isinstance(info_duration, (int, float)) and info_duration > 0
            else float(duration_seconds or 0.0)
        )

        return TranscriptionResult(
            text=full_text,
            language=detected_language,
            language_probability=(
                round(float(probability), 4) if probability is not None else None
            ),
            duration_seconds=effective_duration,
            segments=tuple(segments),
            model_name=self.settings.model_name,
            processing_seconds=round(time.perf_counter() - started, 2),
        )


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()
