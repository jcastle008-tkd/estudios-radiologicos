from __future__ import annotations

import tempfile
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.errors import ModelUnavailableError, NoSpeechDetectedError
from app.main import create_app
from tests.conftest import FakeTranscriber, write_wav


@contextmanager
def build_client(settings: Settings, fake: FakeTranscriber):
    app = create_app(settings=settings, transcriber=fake)
    with TestClient(app) as client:
        yield client


def copy_settings(settings: Settings, **overrides) -> Settings:
    values = {
        "static_dir": settings.static_dir,
        "model_dir": settings.model_dir,
        "max_upload_bytes": settings.max_upload_bytes,
        "max_audio_seconds": settings.max_audio_seconds,
        "ffmpeg_binary": settings.ffmpeg_binary,
        "ffprobe_binary": settings.ffprobe_binary,
        "ffmpeg_timeout_seconds": settings.ffmpeg_timeout_seconds,
        "ffprobe_timeout_seconds": settings.ffprobe_timeout_seconds,
    }
    values.update(overrides)
    return type(settings)(**values)


def upload_wav(client: TestClient, wav_path: Path, *, filename: str = "nota.raro"):
    return client.post(
        "/api/transcribe",
        files={"file": (filename, wav_path.read_bytes(), "application/octet-stream")},
        data={"language": "es"},
    )


def test_config_exposes_limits_and_languages(settings: Settings, fake_transcriber) -> None:
    with build_client(settings, fake_transcriber) as client:
        response = client.get("/api/config")
    assert response.status_code == 200
    payload = response.json()
    assert payload["default_language"] == "es"
    assert payload["max_upload_mb"] == 2
    assert any(item["code"] == "es" for item in payload["languages"])
    assert payload["ffmpeg_ready"] is True


def test_health_reports_ffmpeg(settings: Settings, fake_transcriber) -> None:
    with build_client(settings, fake_transcriber) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["ffmpeg"] is True
    assert payload["ffprobe"] is True
    assert payload["transcriber"]["model"] == "small"


def test_transcribes_valid_audio_with_unknown_extension(
    settings: Settings, fake_transcriber, tmp_path: Path
) -> None:
    wav = write_wav(tmp_path / "voz.wav", seconds=1.0)
    with build_client(settings, fake_transcriber) as client:
        response = upload_wav(client, wav, filename="audio-de-whatsapp.xyz")

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["text"] == fake_transcriber.text
    assert payload["language"] == "es"
    assert payload["model"] == "small"
    assert payload["duration_seconds"] == pytest.approx(1.0, abs=0.15)
    assert len(payload["segments"]) == 1
    assert fake_transcriber.calls[0]["exists_during_call"] is True
    assert fake_transcriber.calls[0]["language"] == "es"


def test_content_type_is_not_trusted_over_real_content(
    settings: Settings, fake_transcriber, tmp_path: Path
) -> None:
    wav = write_wav(tmp_path / "voz.wav", seconds=0.5)
    with build_client(settings, fake_transcriber) as client:
        response = client.post(
            "/api/transcribe",
            files={"file": ("nota", wav.read_bytes(), "text/plain")},
            data={"language": "es"},
        )
    assert response.status_code == 200, response.text
    assert response.json()["text"]


def test_empty_upload_is_rejected(settings: Settings, fake_transcriber) -> None:
    with build_client(settings, fake_transcriber) as client:
        response = client.post(
            "/api/transcribe",
            files={"file": ("vacio.ogg", b"", "audio/ogg")},
            data={"language": "es"},
        )
    assert response.status_code == 400
    assert response.json()["code"] == "archivo_vacio"
    assert not fake_transcriber.calls


def test_invalid_audio_is_rejected(settings: Settings, fake_transcriber) -> None:
    with build_client(settings, fake_transcriber) as client:
        response = client.post(
            "/api/transcribe",
            files={"file": ("falso.ogg", b"no soy audio", "audio/ogg")},
            data={"language": "es"},
        )
    assert response.status_code == 422
    assert response.json()["code"] == "audio_invalido"
    assert not fake_transcriber.calls


def test_upload_over_limit_is_rejected(settings: Settings, fake_transcriber, tmp_path: Path) -> None:
    wav = write_wav(tmp_path / "voz.wav", seconds=0.5)
    limited = copy_settings(settings, max_upload_bytes=512)
    with build_client(limited, fake_transcriber) as client:
        response = upload_wav(client, wav)
    assert response.status_code == 413
    assert response.json()["code"] == "archivo_demasiado_grande"
    assert not fake_transcriber.calls


def test_silent_audio_is_reported_before_whisper(
    settings: Settings, fake_transcriber, tmp_path: Path
) -> None:
    silent = write_wav(tmp_path / "silencio.wav", seconds=1.0, silent=True)
    with build_client(settings, fake_transcriber) as client:
        response = upload_wav(client, silent)
    assert response.status_code == 422
    assert response.json()["code"] == "sin_voz"
    assert not fake_transcriber.calls


def test_no_speech_from_transcriber_is_mapped(
    settings: Settings, tmp_path: Path
) -> None:
    fake = FakeTranscriber(error=NoSpeechDetectedError())
    wav = write_wav(tmp_path / "voz.wav", seconds=0.5)
    with build_client(settings, fake) as client:
        response = upload_wav(client, wav)
    assert response.status_code == 422
    assert response.json()["code"] == "sin_voz"


def test_model_failure_is_mapped(settings: Settings, tmp_path: Path) -> None:
    fake = FakeTranscriber(error=ModelUnavailableError("small"))
    wav = write_wav(tmp_path / "voz.wav", seconds=0.5)
    with build_client(settings, fake) as client:
        response = upload_wav(client, wav)
    assert response.status_code == 503
    assert response.json()["code"] == "modelo_no_disponible"


def test_invalid_language_is_rejected(settings: Settings, fake_transcriber, tmp_path: Path) -> None:
    wav = write_wav(tmp_path / "voz.wav", seconds=0.5)
    with build_client(settings, fake_transcriber) as client:
        response = client.post(
            "/api/transcribe",
            files={"file": ("nota.ogg", wav.read_bytes(), "audio/ogg")},
            data={"language": "klingon"},
        )
    assert response.status_code == 422
    assert response.json()["code"] == "idioma_invalido"
    assert not fake_transcriber.calls


def test_missing_file_returns_clear_validation_error(
    settings: Settings, fake_transcriber
) -> None:
    with build_client(settings, fake_transcriber) as client:
        response = client.post("/api/transcribe", data={"language": "es"})
    assert response.status_code == 422
    assert response.json()["code"] == "solicitud_invalida"


@pytest.mark.parametrize("invalid_content", [b"", b"archivo roto"])
def test_temporary_files_are_cleaned_after_success_and_error(
    settings: Settings, fake_transcriber, tmp_path: Path, monkeypatch, invalid_content: bytes
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    wav = write_wav(tmp_path / "voz.wav", seconds=0.5)
    payload = wav.read_bytes() if not invalid_content else invalid_content

    with build_client(settings, fake_transcriber) as client:
        response = client.post(
            "/api/transcribe",
            files={"file": ("nota.ogg", payload, "audio/ogg")},
            data={"language": "es"},
        )

    assert response.status_code in {200, 422}
    assert not list(tmp_path.glob("estudios-radiologicos-*"))
