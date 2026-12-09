from __future__ import annotations

import wave
from pathlib import Path

import pytest

from app.audio import (
    convert_to_wav,
    inspect_wav,
    prepare_audio,
    probe_audio,
)
from app.errors import (
    AudioTooLongError,
    EmptyFileError,
    InvalidAudioError,
    MediaToolsUnavailableError,
    NoSpeechDetectedError,
)
from tests.conftest import transcode, write_wav


def test_convert_whatsapp_ogg_opus_to_wav(settings, media_tools, tmp_path: Path) -> None:
    source_wav = write_wav(tmp_path / "original.wav", seconds=1.0)
    ogg = transcode(
        source_wav,
        tmp_path / "nota-de-voz.ogg",
        ["-c:a", "libopus", "-b:a", "32k"],
    )

    info = probe_audio(ogg, settings)
    assert info.codec == "opus"
    assert info.duration_seconds == pytest.approx(1.0, abs=0.15)

    destination = tmp_path / "convertido.wav"
    prepare_audio(ogg, destination, settings)

    with wave.open(str(destination), "rb") as wav_file:
        assert wav_file.getnchannels() == 1
        assert wav_file.getframerate() == 16_000
        assert wav_file.getsampwidth() == 2
        assert wav_file.getnframes() > 0


def test_convert_m4a_aac_to_wav(settings, media_tools, tmp_path: Path) -> None:
    source_wav = write_wav(tmp_path / "original.wav", seconds=1.0)
    m4a = transcode(
        source_wav,
        tmp_path / "mensaje.m4a",
        ["-c:a", "aac", "-b:a", "64k"],
    )

    info = probe_audio(m4a, settings)
    assert info.codec in {"aac", "mp4a"}
    destination = tmp_path / "convertido.wav"
    prepare_audio(m4a, destination, settings)
    duration, rate, channels, width = inspect_wav(destination, settings)
    assert duration == pytest.approx(1.0, abs=0.15)
    assert (rate, channels, width) == (16_000, 1, 2)


def test_extension_is_not_used_to_validate(settings, media_tools, tmp_path: Path) -> None:
    wav = write_wav(tmp_path / "audio.wav", seconds=0.5)
    disguised = tmp_path / "nota-de-whatsapp.sin-extension"
    disguised.write_bytes(wav.read_bytes())

    info = probe_audio(disguised, settings)
    assert info.sample_rate == 16_000
    destination = tmp_path / "salida.wav"
    convert_to_wav(disguised, destination, settings)
    assert destination.stat().st_size > 44


def test_empty_file_has_clear_error(settings, tmp_path: Path) -> None:
    empty = tmp_path / "vacio.ogg"
    empty.write_bytes(b"")
    with pytest.raises(EmptyFileError):
        probe_audio(empty, settings)


def test_invalid_or_corrupt_audio_is_rejected(settings, media_tools, tmp_path: Path) -> None:
    invalid = tmp_path / "falso.ogg"
    invalid.write_bytes(b"esto no es un archivo de audio\x00\x01\x02")
    with pytest.raises(InvalidAudioError):
        probe_audio(invalid, settings)


def test_silent_audio_is_reported_as_no_voice(settings, media_tools, tmp_path: Path) -> None:
    silent = write_wav(tmp_path / "silencio.wav", seconds=1.0, silent=True)
    with pytest.raises(NoSpeechDetectedError):
        prepare_audio(silent, tmp_path / "salida.wav", settings)


def test_audio_longer_than_limit_is_rejected(settings, media_tools, tmp_path: Path) -> None:
    source = write_wav(tmp_path / "largo.wav", seconds=2.0)
    short_settings = type(settings)(
        static_dir=settings.static_dir,
        model_dir=settings.model_dir,
        max_upload_bytes=settings.max_upload_bytes,
        max_audio_seconds=1.0,
        ffmpeg_binary=settings.ffmpeg_binary,
        ffprobe_binary=settings.ffprobe_binary,
    )
    with pytest.raises(AudioTooLongError):
        probe_audio(source, short_settings)


def test_missing_ffmpeg_returns_domain_error(settings, tmp_path: Path) -> None:
    wav = write_wav(tmp_path / "audio.wav", seconds=0.2)
    broken = type(settings)(
        static_dir=settings.static_dir,
        model_dir=settings.model_dir,
        ffmpeg_binary="herramienta-inexistente-xyz",
        ffprobe_binary="herramienta-inexistente-xyz",
    )
    with pytest.raises(MediaToolsUnavailableError):
        probe_audio(wav, broken)
