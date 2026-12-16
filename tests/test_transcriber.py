from __future__ import annotations

import sys
import types
from dataclasses import replace
from pathlib import Path

import pytest

from app.config import DEFAULT_INITIAL_PROMPT, Settings
from app.errors import NoSpeechDetectedError
from app.transcriber import WhisperTranscriber


class FakeSegment:
    def __init__(self, text: str, start: float = 0.0, end: float = 1.0) -> None:
        self.text = text
        self.start = start
        self.end = end


class FakeInfo:
    language = "es"
    language_probability = 0.97
    duration = 4.2


class FakeModel:
    instances: list["FakeModel"] = []

    def __init__(self, *args, **kwargs) -> None:
        self.args = args
        self.kwargs = kwargs
        self.transcribe_kwargs: dict | None = None
        self.segments = [FakeSegment(" Hallazgo benigno. "), FakeSegment(" BI-RADS 2. ")]
        FakeModel.instances.append(self)

    def transcribe(self, audio: str, **kwargs):
        self.transcribe_kwargs = kwargs
        return iter(self.segments), FakeInfo()


@pytest.fixture
def fake_whisper(monkeypatch):
    FakeModel.instances.clear()
    module = types.SimpleNamespace(WhisperModel=FakeModel)
    monkeypatch.setitem(sys.modules, "faster_whisper", module)
    return FakeModel


@pytest.fixture
def whisper_settings(tmp_path: Path) -> Settings:
    return Settings(
        static_dir=tmp_path / "static",
        model_dir=tmp_path / "models",
        max_upload_bytes=1024 * 1024,
        max_audio_seconds=60,
        initial_prompt=DEFAULT_INITIAL_PROMPT,
        hotwords="BI-RADS,tomosíntesis",
    )


def test_spanish_uses_medical_prompt(fake_whisper, whisper_settings) -> None:
    transcriber = WhisperTranscriber(whisper_settings)
    result = transcriber.transcribe(Path("audio.wav"), "es", 4.2)

    model = fake_whisper.instances[0]
    assert model.transcribe_kwargs["language"] == "es"
    assert "mamografía" in model.transcribe_kwargs["initial_prompt"]
    assert "BI-RADS" in model.transcribe_kwargs["initial_prompt"]
    assert model.transcribe_kwargs["hotwords"] == "BI-RADS,tomosíntesis"
    assert model.transcribe_kwargs["vad_filter"] is True
    assert result.text == "Hallazgo benigno. BI-RADS 2."
    assert result.language == "es"
    assert result.segments[0].start == 0.0


def test_auto_language_does_not_force_spanish_prompt(fake_whisper, whisper_settings) -> None:
    transcriber = WhisperTranscriber(whisper_settings)
    transcriber.transcribe(Path("audio.wav"), "auto")
    kwargs = fake_whisper.instances[0].transcribe_kwargs
    assert kwargs["language"] is None
    assert "initial_prompt" not in kwargs


def test_other_language_does_not_use_spanish_prompt(fake_whisper, whisper_settings) -> None:
    transcriber = WhisperTranscriber(whisper_settings)
    transcriber.transcribe(Path("audio.wav"), "en")
    kwargs = fake_whisper.instances[0].transcribe_kwargs
    assert kwargs["language"] == "en"
    assert "initial_prompt" not in kwargs


def test_glossary_is_used_when_there_are_no_env_overrides(fake_whisper, whisper_settings) -> None:
    settings = replace(whisper_settings, initial_prompt=None, hotwords=None)
    transcriber = WhisperTranscriber(settings)
    transcriber.transcribe(Path("audio.wav"), "es")

    kwargs = fake_whisper.instances[0].transcribe_kwargs
    assert "BI-RADS" in kwargs["initial_prompt"]
    assert "mamografía" in kwargs["initial_prompt"]
    assert "radioterapia" in kwargs["hotwords"]
    assert transcriber.status()["glossary"]["terms"] >= 800
    assert transcriber.status()["glossary"]["loaded"] is True


def test_glossary_is_not_applied_to_auto_or_other_languages(fake_whisper, whisper_settings) -> None:
    settings = replace(whisper_settings, initial_prompt=None, hotwords=None)
    for language in ("auto", "en"):
        transcriber = WhisperTranscriber(settings)
        transcriber.transcribe(Path("audio.wav"), language)

    for model in fake_whisper.instances:
        assert "initial_prompt" not in model.transcribe_kwargs
        assert "hotwords" not in model.transcribe_kwargs


def test_empty_env_overrides_disable_glossary_for_spanish(fake_whisper, whisper_settings) -> None:
    settings = replace(whisper_settings, initial_prompt="", hotwords="")
    transcriber = WhisperTranscriber(settings)
    transcriber.transcribe(Path("audio.wav"), "es")

    kwargs = fake_whisper.instances[0].transcribe_kwargs
    assert "initial_prompt" not in kwargs
    assert "hotwords" not in kwargs


def test_model_is_loaded_only_once(fake_whisper, whisper_settings) -> None:
    transcriber = WhisperTranscriber(whisper_settings)
    transcriber.transcribe(Path("audio.wav"), "es")
    transcriber.transcribe(Path("audio.wav"), "es")
    assert len(fake_whisper.instances) == 1


def test_empty_segments_raise_no_speech(fake_whisper, whisper_settings) -> None:
    fake_whisper.instances.clear()

    original_init = fake_whisper.__init__

    def init_without_segments(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self.segments = []

    fake_whisper.__init__ = init_without_segments
    try:
        transcriber = WhisperTranscriber(whisper_settings)
        with pytest.raises(NoSpeechDetectedError):
            transcriber.transcribe(Path("audio.wav"), "es")
    finally:
        fake_whisper.__init__ = original_init
