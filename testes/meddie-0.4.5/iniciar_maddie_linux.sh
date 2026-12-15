#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")"
if [[ -x .venv/bin/python ]]; then
    export PATH="$PWD/.venv/bin:$PATH"
    exec .venv/bin/python main.py
fi
exec python3 main.py
