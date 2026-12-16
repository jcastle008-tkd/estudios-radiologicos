"""Glosario fijo de terminología para sesgar la transcripción.

El archivo ``terminology.json`` es la fuente de verdad. Desde él se construyen:

* El prompt inicial que se envía a Whisper (contexto en español).
* Las ``hotwords`` que refuerzan términos que no caben en el prompt.
* Un recuento de términos para diagnóstico.

El glosario se puede alimentar editando el JSON. Los términos con ``priority``
más baja se seleccionan primero y, dentro de la misma prioridad, se respeta el
orden del archivo. Los presupuestos de caracteres evitan superar el límite de
contexto de Whisper.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import DEFAULT_INITIAL_PROMPT

logger = logging.getLogger(__name__)

DEFAULT_PROMPT_INTRO = (
    "Transcripción de una consulta médica en español sobre mamografía y "
    "radiología. Vocabulario: "
)
DEFAULT_PROMPT_MAX_CHARS = 420
DEFAULT_HOTWORDS_MAX_CHARS = 380
_MIN_BUDGET = 80
_MAX_BUDGET = 1200


@dataclass(frozen=True, slots=True)
class GlossaryEntry:
    term: str
    priority: int = 3
    enabled: bool = True
    source: str = "manual"


@dataclass(frozen=True, slots=True)
class Glossary:
    """Glosario cargado y ya convertido a prompt y hotwords."""

    entries: tuple[GlossaryEntry, ...]
    prompt: str
    hotwords: str
    prompt_terms: tuple[str, ...] = ()
    hotword_terms: tuple[str, ...] = ()
    prompt_max_chars: int = DEFAULT_PROMPT_MAX_CHARS
    hotwords_max_chars: int = DEFAULT_HOTWORDS_MAX_CHARS
    source_url: str | None = None
    error: str | None = None

    @property
    def term_count(self) -> int:
        return sum(1 for entry in self.entries if entry.enabled)

    @classmethod
    def fallback(cls, error: str) -> "Glossary":
        return cls(
            entries=(),
            prompt=DEFAULT_INITIAL_PROMPT,
            hotwords="",
            error=error,
        )

    @classmethod
    def load(cls, path: Path) -> "Glossary":
        """Carga el glosario; ante un error devuelve un fallback seguro."""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            message = f"No se pudo cargar el glosario {path.name}: {exc}"
            logger.warning(message)
            return cls.fallback(message)

        if not isinstance(data, dict):
            message = "El glosario debe ser un objeto JSON."
            logger.warning(message)
            return cls.fallback(message)

        raw_entries = data.get("entries")
        if not isinstance(raw_entries, list):
            message = "El glosario no contiene una lista 'entries'."
            logger.warning(message)
            return cls.fallback(message)

        entries: list[GlossaryEntry] = []
        seen: set[str] = set()
        for raw in raw_entries:
            if not isinstance(raw, dict):
                continue
            term = _clean_term(raw.get("term"))
            if not term:
                continue
            key = term.casefold()
            if key in seen:
                continue
            enabled = raw.get("enabled", True)
            if not isinstance(enabled, bool):
                enabled = True
            priority = raw.get("priority", 3)
            if not isinstance(priority, int) or not 1 <= priority <= 3:
                priority = 3
            source = raw.get("source")
            if not isinstance(source, str) or not source.strip():
                source = "manual"
            entries.append(
                GlossaryEntry(
                    term=term,
                    priority=priority,
                    enabled=enabled,
                    source=source.strip(),
                )
            )
            seen.add(key)

        if not entries:
            message = "El glosario no contiene términos válidos."
            logger.warning(message)
            return cls.fallback(message)

        prompt_cfg = data.get("prompt") if isinstance(data.get("prompt"), dict) else {}
        hotwords_cfg = (
            data.get("hotwords") if isinstance(data.get("hotwords"), dict) else {}
        )
        intro = _clean_intro(prompt_cfg.get("intro")) or DEFAULT_PROMPT_INTRO
        if intro and not intro.endswith(" "):
            intro += " "
        prompt_max = _budget(
            prompt_cfg.get("max_chars"), DEFAULT_PROMPT_MAX_CHARS
        )
        hotwords_max = _budget(
            hotwords_cfg.get("max_chars"), DEFAULT_HOTWORDS_MAX_CHARS
        )

        prompt, prompt_terms = _select_terms(entries, intro, prompt_max, set())
        if not prompt_terms:
            # Si el presupuesto no deja incluir ningún término, es preferible
            # conservar el prompt probado del proyecto antes que perder contexto.
            logger.warning("El presupuesto del glosario no permite incluir términos.")
            return cls.fallback("El presupuesto del glosario no permite incluir términos.")

        hotwords, hotword_terms = _select_terms(entries, "", hotwords_max, set(prompt_terms))

        source_cfg = data.get("source") if isinstance(data.get("source"), dict) else {}
        source_url = source_cfg.get("url")
        if not isinstance(source_url, str):
            source_url = None

        logger.info(
            "Glosario cargado: %s términos habilitados, %s en prompt, %s en hotwords",
            sum(1 for entry in entries if entry.enabled),
            len(prompt_terms),
            len(hotword_terms),
        )
        return cls(
            entries=tuple(entries),
            prompt=prompt,
            hotwords=hotwords,
            prompt_terms=tuple(prompt_terms),
            hotword_terms=tuple(hotword_terms),
            prompt_max_chars=prompt_max,
            hotwords_max_chars=hotwords_max,
            source_url=source_url,
        )


def _clean_term(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip(" \t\r\n.;:")


def _clean_intro(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip()


def _budget(value: Any, default: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return max(_MIN_BUDGET, min(_MAX_BUDGET, value))


def _select_terms(
    entries: list[GlossaryEntry],
    prefix: str,
    max_chars: int,
    excluded: set[str],
) -> tuple[str, list[str]]:
    """Selecciona términos por prioridad y orden hasta agotar el presupuesto."""
    ordered = sorted(
        (entry for entry in entries if entry.enabled),
        key=lambda entry: entry.priority,
    )
    used = {term.casefold() for term in excluded}
    terms: list[str] = []
    chars = len(prefix)
    for entry in ordered:
        key = entry.term.casefold()
        if key in used:
            continue
        piece = (", " if terms else "") + entry.term
        if chars + len(piece) > max_chars:
            continue
        terms.append(entry.term)
        chars += len(piece)
        used.add(key)
    text = prefix + ", ".join(terms)
    return text, terms
