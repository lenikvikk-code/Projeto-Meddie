"""Ponto de entrada da Meddie I.A."""

from __future__ import annotations

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from maddie import config, personality  # noqa: E402


def _fatal(msg: str) -> None:
    """Mostra erro de inicialização numa caixa de diálogo (funciona com pythonw)."""
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Meddie I.A. — erro ao iniciar", msg)
        root.destroy()
    except Exception:
        pass
    print(msg, file=sys.stderr)
    sys.exit(1)


def main() -> None:
    try:
        cfg = config.load(BASE_DIR / "config.json")
        persona_path = Path(cfg.persona_file)
        if not persona_path.is_absolute():
            persona_path = BASE_DIR / cfg.persona_file.replace("\\", "/")
        persona = personality.load_persona(persona_path)
    except (config.ConfigError, personality.PersonalityError) as exc:
        _fatal(str(exc))
        return
    try:
        from maddie import gui
    except ImportError as exc:
        if getattr(exc, "name", "") in {"_tkinter", "tkinter"}:
            if sys.platform.startswith("linux"):
                msg = ("O Tkinter não está instalado para esta versão do Python. "
                       "No Debian/Ubuntu, instale com 'sudo apt install python3-tk'; "
                       "no Fedora, use 'sudo dnf install python3-tkinter'.")
            else:
                msg = "O Tkinter não está disponível nesta instalação do Python."
            _fatal(msg)
            return
        raise
    gui.run(cfg, persona, BASE_DIR)


if __name__ == "__main__":
    main()
