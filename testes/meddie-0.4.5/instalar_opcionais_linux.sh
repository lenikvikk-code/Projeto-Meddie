#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")"
case "$*" in
    voz) perfil=voz ;;
    mcp) perfil=mcp ;;
    todos) perfil=opcionais ;;
    *) echo "Uso: bash instalar_opcionais_linux.sh voz|mcp|todos" >&2; exit 2 ;;
esac

echo "Instalação opcional via internet na .venv local."
if [[ "$perfil" != mcp ]]; then
    echo "O perfil inclui o download dos modelos de voz."
fi
check_python() {
    if [[ "$perfil" == mcp ]]; then
        "$1" -c 'import sys, tkinter; sys.exit(sys.version_info < (3,11))'
        return
    fi
    "$1" -c 'import sys, tkinter; sys.exit(0 if (3,12) <= sys.version_info[:2] <= (3,13) and sys.maxsize > 2**32 else 1)'
}
py=.venv/bin/python
if [[ ! -e .venv ]]; then
    for python in python3.13 python3.12 python3 python3.11; do
        if command -v "$python" >/dev/null && check_python "$python"; then
            "$python" -m venv .venv
            break
        fi
    done
fi
if [[ ! -x "$py" ]] || ! check_python "$py" || ! "$py" -c 'import sys; sys.exit(sys.prefix == sys.base_prefix)'; then
    echo "Confira o Python 3.12 ou 3.13 de 64 bits com Tkinter, venv e a pasta .venv. Veja LICENCAS.md." >&2
    exit 1
fi
"$py" -m pip --require-virtualenv install -r "requirements-$perfil.txt"
"$py" -m pip check
if [[ "$perfil" != mcp ]]; then
    "$py" instalar_modelos.py
fi
echo "Instalação concluída. Use bash iniciar_maddie_linux.sh."
