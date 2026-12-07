#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if ! command -v ollama >/dev/null 2>&1; then
    echo "[Meddie] Comando 'ollama' não encontrado. Instale o Ollama primeiro." >&2
    exit 1
fi

if ! ollama show qwen3.5:4b >/dev/null 2>&1; then
    echo "[Meddie] Baixando qwen3.5:4b (cerca de 3,3 GB)..."
    ollama pull qwen3.5:4b
fi

source_modelfile="$(ollama show qwen3.5:4b --modelfile)"
from_line="$(printf '%s\n' "$source_modelfile" | awk '/^FROM / { print; found = 1 } END { if (!found) exit 1 }')"
modelfile="$(mktemp)"
trap 'rm -f "$modelfile"' EXIT

printf '%s\n' "$from_line" \
    'RENDERER qwen3.5' \
    'PARSER qwen3.5' \
    'PARAMETER temperature 1' \
    'PARAMETER top_k 20' \
    'PARAMETER top_p 0.95' \
    'PARAMETER presence_penalty 1.5' > "$modelfile"

ollama create qwen3.5-texto:4b -f "$modelfile"
echo "[Meddie] Pronto: modelo qwen3.5-texto:4b criado."
