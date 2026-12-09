from __future__ import annotations

import math
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.errors import AppError  # noqa: E402
from app.transcriber import TranscriptSegment, TranscriptionResult  # noqa: E402

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


@pytest.fixture(scope="session")
def media_tools() -> tuple[str, str]:
    if not FFMPEG or not FFPROBE:
        pytest.skip("FFmpeg/FFprobe no están instalados en PATH")
    return FFMPEG, FFPROBE


def write_wav(
    path: Path,
    *,
    seconds: float = 1.0,
    sample_rate: int = 16_000,
    silent: bool = False,
) -> Path:
    """Genera un WAV mono de 16 bits con un tono audible o silencio digital."""
    frame_count = max(1, int(seconds * sample_rate))
    if silent:
        frames = b"\x00\x00" * frame_count
    else:
        buffer = bytearray()
        for index in range(frame_count):
            sample = int(0.28 * 32767 * math.sin(2 * math.pi * 440 * index / sample_rate))
            buffer.extend(struct.pack("<h", sample))
        frames = bytes(buffer)

    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(frames)
    return path


def transcode(source: Path, destination: Path, codec_args: list[str]) -> Path:
    proc = subprocess.run(
        [
            FFMPEG or "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            *codec_args,
            str(destination),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        pytest.skip(f"FFmpeg no dispone del codificador solicitado: {proc.stderr[:300]}")
    return destination


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        static_dir=ROOT / "static",
        model_dir=tmp_path / "models",
        max_upload_bytes=2 * 1024 * 1024,
        max_audio_seconds=60,
        ffmpeg_binary=FFMPEG or "ffmpeg",
        ffprobe_binary=FFPROBE or "ffprobe",
        ffmpeg_timeout_seconds=60,
        ffprobe_timeout_seconds=15,
    )


class FakeTranscriber:
    def __init__(
        self,
        *,
        text: str = "Paciente con control de mamografía y BI-RADS 2.",
        error: AppError | None = None,
    ) -> None:
        self.text = text
        self.error = error
        self.calls: list[dict[str, object]] = []
        self.loaded = False

    def load(self) -> None:
        self.loaded = True

    def transcribe(
        self,
        wav_path: Path,
        language: str = "es",
        duration_seconds: float | None = None,
    ) -> TranscriptionResult:
        self.calls.append(
            {
                "path": wav_path,
                "language": language,
                "duration": duration_seconds,
                "exists_during_call": wav_path.exists(),
            }
        )
        if self.error is not None:
            raise self.error
        return TranscriptionResult(
            text=self.text,
            language=language if language != "auto" else "es",
            language_probability=0.98,
            duration_seconds=float(duration_seconds or 1.0),
            segments=(
                TranscriptSegment(start=0.0, end=float(duration_seconds or 1.0), text=self.text),
            ),
            model_name="small",
            processing_seconds=0.05,
        )


@pytest.fixture
def fake_transcriber() -> FakeTranscriber:
    return FakeTranscriber()
