"""Registro de métricas por chamada ao modelo (v0.3.5, trazido para a 0.4.1), em JSONL.

Inspirado no módulo `traces/` do OpenJarvis (Apache-2.0), com uma diferença de
privacidade: aqui NÃO se grava texto. Nem a mensagem do usuário, nem a resposta,
nem o nome do arquivo anexado. Só números (tempos, tokens) e o nome das
ferramentas que dispararam. Serve para acompanhar a velocidade no uso real, sem
precisar rodar a bateria.

Desliga em `traces.enabled` no config.json. Falha de gravação nunca derruba a conversa.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

MAX_BYTES = 5 * 2**20   # ao passar disso, o arquivo vira .1 e começa outro


class TraceLog:
    def __init__(self, path: str | Path, enabled: bool = True):
        self.path = Path(path)
        self.enabled = enabled
        self._lock = threading.Lock()
        self.last_error = ""

    def write(self, kind: str, **fields) -> None:
        if not self.enabled:
            return
        row = {"quando": datetime.now().isoformat(timespec="seconds"), "tipo": kind}
        row.update({k: (round(v, 3) if isinstance(v, float) else v) for k, v in fields.items()})
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.exists() and self.path.stat().st_size > MAX_BYTES:
                    self.path.replace(self.path.with_suffix(self.path.suffix + ".1"))
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError as exc:
            self.last_error = str(exc)


def stats_fields(stats) -> dict:
    """Campos de um ChatStats que interessam ao registro."""
    return {"tokens_cache": stats.cached_tokens, "tokens_prompt": stats.prompt_tokens, "tokens_saida": stats.output_tokens,
            "prompt_s": stats.prompt_eval_s, "geracao_s": stats.eval_s, "carga_s": stats.load_s,
            "tok_s": stats.tokens_per_s}


def read_all(path: str | Path) -> list[dict]:
    """Lê o registro (linhas ilegíveis são ignoradas)."""
    rows = []
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    except OSError:
        pass
    return rows
