from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.config import BASE_DIR, DEFAULT_INITIAL_PROMPT
from app.glossary import Glossary


def write_glossary(path: Path, entries, *, prompt_intro="Vocabulario: ", prompt_max=80, hot_max=80):
    payload = {
        "version": 1,
        "prompt": {"intro": prompt_intro, "max_chars": prompt_max},
        "hotwords": {"max_chars": hot_max},
        "entries": entries,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_project_glossary_loads_and_builds_prompt() -> None:
    glossary = Glossary.load(BASE_DIR / "terminology.json")

    assert glossary.error is None
    assert glossary.term_count >= 800
    assert "BI-RADS" in glossary.prompt
    assert "mamografía" in glossary.prompt
    assert "HER2" in glossary.prompt
    assert glossary.hotwords
    assert len(glossary.prompt) <= glossary.prompt_max_chars
    assert len(glossary.hotwords) <= glossary.hotwords_max_chars
    assert glossary.source_url == (
        "https://www.radiologyinfo.org/es/glossary-index?showall=true"
    )
    assert len(glossary.prompt_terms) + len(glossary.hotword_terms) > 30


def test_priority_order_budget_and_disabled_entries(tmp_path: Path) -> None:
    path = write_glossary(
        tmp_path / "terminology.json",
        [
            {"term": "término secundario", "priority": 3},
            {"term": "término prioritario uno", "priority": 1},
            {"term": "término deshabilitado", "priority": 1, "enabled": False},
            {"term": "término prioritario dos", "priority": 1},
            {"term": "TÉRMINO PRIORITARIO UNO", "priority": 1},
        ],
        prompt_max=65,
        hot_max=40,
    )
    glossary = Glossary.load(path)

    assert glossary.prompt_terms == (
        "término prioritario uno",
        "término prioritario dos",
    )
    assert glossary.prompt.startswith("Vocabulario: ")
    assert "término deshabilitado" not in glossary.prompt
    assert "término deshabilitado" not in glossary.hotwords
    assert glossary.hotword_terms == ("término secundario",)
    assert len(glossary.prompt) <= 65
    assert len(glossary.hotwords) <= 40


def test_disabled_terms_do_not_appear(tmp_path: Path) -> None:
    path = write_glossary(
        tmp_path / "terminology.json",
        [
            {"term": "activo", "priority": 1},
            {"term": "inactivo", "priority": 1, "enabled": False},
        ],
        prompt_max=80,
        hot_max=80,
    )
    glossary = Glossary.load(path)
    assert glossary.prompt_terms == ("activo",)
    assert "inactivo" not in glossary.prompt
    assert "inactivo" not in glossary.hotwords


@pytest.mark.parametrize(
    "content",
    [
        None,
        "{no es json",
        json.dumps({"entries": []}),
        json.dumps({"version": 1}),
    ],
)
def test_invalid_or_missing_glossary_uses_fallback(tmp_path: Path, content) -> None:
    path = tmp_path / "terminology.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")

    glossary = Glossary.load(path)

    assert glossary.error
    assert glossary.prompt == DEFAULT_INITIAL_PROMPT
    assert glossary.hotwords == ""
    assert glossary.term_count == 0


def test_glossary_can_be_fed_with_new_terms(tmp_path: Path) -> None:
    path = write_glossary(
        tmp_path / "terminology.json",
        [{"term": "término base", "priority": 1}],
        prompt_max=90,
        hot_max=40,
    )
    first = Glossary.load(path)
    assert first.prompt_terms == ("término base",)

    path = write_glossary(
        path,
        [
            {"term": "nuevo término", "priority": 1, "source": "manual"},
            {"term": "término base", "priority": 1},
        ],
        prompt_max=90,
        hot_max=40,
    )
    second = Glossary.load(path)
    assert second.prompt_terms == ("nuevo término", "término base")
    assert second.prompt.index("nuevo término") < second.prompt.index("término base")
