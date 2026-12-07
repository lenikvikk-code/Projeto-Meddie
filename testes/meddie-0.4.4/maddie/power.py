"""Energia e saúde do sistema (Windows). Tudo aqui falha em silêncio fora do Windows.

Motivos (medidos):
- Na bateria a geração cai de 6,4 para 3,4-4,7 tok/s (14/11/2026): a interface avisa.
- A suspensão do notebook congelou respostas durante as baterias de teste: enquanto a
  Meddie trabalha, o Windows é impedido de suspender (a tela ainda pode apagar).
- Em 21/11/2026 o "ollama app.exe" (ícone da bandeja) estava com 4,2 GB de RAM depois
  de 4 dias aberto, deixando 3 GB livres; reiniciá-lo liberou 3,8 GB e a leitura do
  prompt foi de 25 para 44 tok/s. A interface avisa quando ele passa do limite.
"""

from __future__ import annotations

import csv
import io
import subprocess
import sys

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
TRAY_APP = "ollama app.exe"
TRAY_LIMIT_MB = 1500


def on_battery() -> bool | None:
    """True na bateria, False na tomada, None se não der para saber."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        class _Status(ctypes.Structure):
            _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                        ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                        ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]

        s = _Status()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
            return None
        return {0: True, 1: False}.get(s.ACLineStatus)
    except Exception:
        return None


def keep_awake(busy: bool) -> None:
    """Impede (busy=True) ou volta a permitir a suspensão automática.

    Chamar sempre da mesma thread (a da interface): o pedido vale por thread.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if busy else 0)
        ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(flags))
    except Exception:
        pass


def process_memory_mb(image: str) -> int | None:
    """Memória (MB) do processo pelo nome do executável, via tasklist. None se não achou."""
    if sys.platform != "win32":
        return None
    try:
        out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {image}", "/FO", "CSV", "/NH"],
                             capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    total = None
    for row in csv.reader(io.StringIO(out)):
        if len(row) >= 5 and row[0].lower() == image.lower():
            digits = "".join(ch for ch in row[4] if ch.isdigit())  # "4.307.996 K"
            if digits:
                total = (total or 0) + int(digits) // 1024
    return total


def tray_warning() -> str | None:
    """Texto de aviso se o Ollama da bandeja estiver segurando RAM demais."""
    mb = process_memory_mb(TRAY_APP)
    if mb is None or mb < TRAY_LIMIT_MB:
        return None
    gb = f"{mb / 1024:.1f}".replace(".", ",")
    return (f"O Ollama da bandeja (ollama app.exe) está usando {gb} GB de RAM, o que deixa a Meddie "
            "mais lenta. Feche o Ollama pelo ícone da bandeja e abra de novo (ou reinicie o computador).")
