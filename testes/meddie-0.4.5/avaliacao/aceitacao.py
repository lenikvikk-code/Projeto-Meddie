"""Aceitação local na tomada. Sem microfone, janelas visíveis ou histórico pessoal.

Uso explícito --real --saida arquivo-novo.json. Mede três partidas frias do
motor, dez quentes e uma sessão de 70 mensagens sintéticas em ao menos 30 min.
Não execute com outras sessões de Ollama. Não há gravação do diálogo.
"""
from __future__ import annotations

import argparse
import re
from unicodedata import normalize
from dataclasses import replace
import json
from pathlib import Path
import sys
import time
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from avaliacao import validar_045 as bench
from maddie import config, personality
from maddie.ollama_client import OllamaClient
from maddie.core import Conversation
from maddie.engine import ChatSession
from maddie.speech_text import _number


def resource_check(client):
    import psutil
    b = psutil.sensors_battery()
    if b and not b.power_plugged:
        raise RuntimeError("na bateria")
    for _ in range(12):
        free = psutil.virtual_memory().available / 2**30
        if free >= 1.25:
            break
        if free < .85:
            raise RuntimeError("pressão de memória")
        time.sleep(5)
        b = psutil.sensors_battery()
        if b and not b.power_plugged:
            raise RuntimeError("na bateria")
    else:
        raise RuntimeError("pressão de memória persistente")
    if any(m["name"] != client.cfg.model for m in client.running_models()):
        raise RuntimeError("outro modelo em uso")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--real", action="store_true", required=True)
    parser.add_argument("--saida", type=Path, required=True)
    parser.add_argument("--somente-sessao", action="store_true", help="pular a medição separada das partidas")
    parser.add_argument("--compacta", action="store_true", help="8.192 tokens e seis threads")
    args = parser.parse_args()
    args.serie = "longa"
    if args.saida.exists():
        parser.error("Use um arquivo novo.")
    args.mostrar = args.voz_textual = False
    cfg = replace(config.load(ROOT / "config.json"), seed=45, base_memory_enabled=False,
                  traces_enabled=False, chats_save=False)
    if args.compacta:
        cfg = config.replace(cfg, num_ctx=8192, num_thread=6, memory_max_tokens=5900)
    persona = personality.load_persona(ROOT / cfg.persona_file)
    c = OllamaClient(cfg)
    if c.running_models():
        raise SystemExit("Ollama em uso, teste adiado.")
    try:
        resource_check(c)
    except RuntimeError as exc:
        raise SystemExit("Ensaio adiado. Motivo: " + str(exc))
    c.sent_think, c.thought_chars = False, 0
    rows = []
    report = {"amostras": rows, "serie": "uma sessão contínua com pausas",
              "modelo": cfg.model, "contexto": cfg.num_ctx, "threads": cfg.num_thread}
    start = None

    def measure(label, fn, **kwargs):
        resource_check(c)
        meta = dict(versao="0.4.5", teste="aceitacao", **kwargs)
        return bench.measure(rows, meta, label, c, args, fn)

    def warm(row):
        st = s.warm_up()
        row.update(carga_s=st.load_s, processamento_s=st.prompt_eval_s,
                   tokens_cache=st.cached_tokens)

    def snapshot():
        if start:
            report["duracao_sessao_s"] = time.monotonic() - start
        report["resumo"] = bench.summarize(rows)
        temp = args.saida.with_suffix(".partial")
        temp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        temp.replace(args.saida)

    try:
        with tempfile.TemporaryDirectory() as base:
            for n in range(0 if args.somente_sessao else 3):
                if n:
                    c.unload_model(timeout=15)
                    for _ in range(30):
                        if not c.running_models():
                            break
                        time.sleep(.5)
                    else:
                        raise RuntimeError("carga concorrente")
                s = ChatSession(cfg, persona, base, client=c)
                if not measure("fria", warm):
                    return 1
                snapshot()
            for n in range(1 if args.somente_sessao else 10):
                s = ChatSession(cfg, persona, base, client=c)
                if not measure("preparo" if args.somente_sessao else "quente", warm):
                    return 1
            snapshot()
            core = Conversation(s)
            start = time.monotonic()
            cases = [case for n in range(10) for case in bench.cases(n, True)]
            for i, (size, text, expected) in enumerate(cases):
                # Deixe o notebook livre entre os pedidos. Não comprima as pausas
                # se alguma resposta longa consumir o intervalo de uma pergunta.
                target = start + 1800 * i / (len(cases)-1)
                while time.monotonic() < target:
                    time.sleep(min(5, max(0, target - time.monotonic())))
                    resource_check(c)
                measure(size, lambda row: bench.message(s, core, text, expected, row, args),
                        ordem=i+1)
                if size == "media" and expected and rows[-1]["estado"] == "ok":
                    response = normalize("NFC", s.last.reply.casefold())
                    term = rf"\b(?:{expected}|{re.escape(_number(int(expected)))})\b"
                    rows[-1]["numero_ou_extenso"] = bool(re.search(term, response))
                snapshot()
                if rows[-1]["estado"] in ("erro", "possivel_suspensao"):
                    break
            report["trocas"] = len(s.memory)
    except RuntimeError as exc:
        report["interrupcao"] = str(exc)
        print(exc)
        return 1
    except KeyboardInterrupt:
        report["interrupcao"] = "manual"
        return 130
    finally:
        snapshot()
        c.unload_model()
    return int(len(rows) != (71 if args.somente_sessao else 83) or any(row["estado"] != "ok" for row in rows))


if __name__ == "__main__":
    sys.exit(main())
