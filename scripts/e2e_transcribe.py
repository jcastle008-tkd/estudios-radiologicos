#!/usr/bin/env python
"""Prueba real de extremo a extremo contra la API, usando Whisper local.

Uso:
    python scripts/e2e_transcribe.py samples/consulta-mamografia.ogg

La primera ejecución descarga el modelo configurado en ``WHISPER_MODEL``.
Requiere FFmpeg/FFprobe en PATH y las dependencias de requirements-dev.txt.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Transcripción E2E con la API real")
    parser.add_argument(
        "audio",
        nargs="?",
        default=str(ROOT / "samples" / "consulta-mamografia.ogg"),
        help="Ruta del audio a transcribir",
    )
    parser.add_argument(
        "--language",
        default="es",
        help="Código de idioma o 'auto' (por defecto: es)",
    )
    parser.add_argument(
        "--output",
        default=str(ROOT / "docs" / "evidencia-e2e.json"),
        help="Archivo JSON de salida",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    source = Path(args.audio).expanduser().resolve()
    if not source.is_file():
        print(f"No existe el audio: {source}", file=sys.stderr)
        return 2

    settings = Settings.from_env()
    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    started = time.perf_counter()
    with TestClient(create_app(settings=settings)) as client:
        with source.open("rb") as audio_file:
            response = client.post(
                "/api/transcribe",
                files={"file": (source.name, audio_file, "application/octet-stream")},
                data={"language": args.language},
            )

    elapsed = round(time.perf_counter() - started, 2)
    if response.status_code != 200:
        print(f"HTTP {response.status_code}: {response.text}", file=sys.stderr)
        return 1

    payload = response.json()
    payload["e2e_elapsed_seconds"] = elapsed
    payload["source"] = source.name
    payload["model"] = payload.get("model") or settings.model_name
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    print(f"\nEvidencia guardada en {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
