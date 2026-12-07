#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

if ! python3 -c 'import tkinter' >/dev/null 2>&1; then
    echo "[Meddie] Tkinter não está instalado para este Python." >&2
    echo "[Meddie] Debian/Ubuntu: sudo apt install python3-tk" >&2
    echo "[Meddie] Fedora: sudo dnf install python3-tkinter" >&2
    exit 1
fi

if [ ! -d .venv ]; then
    python3 -m venv .venv
fi

PYTHON=".venv/bin/python"
"$PYTHON" -m pip install --upgrade -r requirements.txt

if ! "$PYTHON" -c 'from urllib.request import urlopen; urlopen("http://127.0.0.1:11434/api/version", timeout=2)' >/dev/null 2>&1; then
    if command -v ollama >/dev/null 2>&1; then
        echo "[Meddie] Iniciando o servidor do Ollama em segundo plano..."
        ollama serve >/dev/null 2>&1 </dev/null &
    else
        echo "[Meddie] Aviso: comando 'ollama' não encontrado. Consulte o README para instalar."
    fi
fi

exec "$PYTHON" main.py
