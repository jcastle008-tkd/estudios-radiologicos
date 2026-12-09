#!/usr/bin/env bash
# Arranque local en macOS/Linux.
# Uso:  ./scripts/run.sh
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ ! -x ".venv/bin/python" ]]; then
  echo "No existe .venv. Crea el entorno e instala las dependencias (ver README)." >&2
  exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "Aviso: FFmpeg no está en PATH. La app arrancará, pero no podrá convertir audios." >&2
fi

echo "Iniciando en http://127.0.0.1:8000 ..."
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
