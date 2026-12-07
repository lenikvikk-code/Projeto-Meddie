"""Ações de sistema operacional usadas pela interface."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def open_in_file_manager(path: str | Path, *, reveal: bool = False) -> None:
    """Abre um caminho ou sua pasta no gerenciador de arquivos do sistema."""
    target = Path(path).resolve()
    if sys.platform == "win32":
        if reveal:
            try:
                subprocess.Popen(f'explorer /select,"{target}"')
            except OSError:
                os.startfile(str(target.parent))
        else:
            os.startfile(str(target))
        return
    if sys.platform.startswith("linux"):
        if reveal:
            target = target.parent
        subprocess.Popen(["xdg-open", str(target)])
        return
    raise OSError(f"Abrir caminhos não é compatível com esta plataforma: {sys.platform}")
