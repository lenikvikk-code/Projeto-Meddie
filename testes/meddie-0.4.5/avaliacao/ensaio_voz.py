"""Ensaio de voz sintética, sem abrir microfone ou alto-falantes. Uso no Windows.

python avaliacao/ensaio_voz.py --real --pares 10
Um par passa a mesma pergunta pelo modo progressivo e pelo modo completo.
A entrada e a saída são blocos PCM em memória. O relógio do dispositivo de
entrada só é simulado durante a pausa final, a saída aceita dados sem atraso.
A primeira escrita não equivale ao primeiro som audível num dispositivo real.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import replace
import json
import math
from pathlib import Path
import queue
from statistics import median
import sys
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from maddie import config, personality
from maddie.core import Conversation
from maddie.engine import ChatSession
from maddie.ollama_client import OllamaClient
from maddie.voice import VoiceSession, synthesize
from maddie.voice_input import RATE, FRAME

PROMPTS = ("Que horas são?", "Responda em duas frases curtas. Para que serve o café?",
           "Diga só o resultado de três mais cinco.", "Que dia é hoje?",
           "Em duas frases curtas, o que é a chuva?")


class AudioEmMemoria:
    PortAudioError = OSError

    def __init__(self, samples):
        self.samples = samples
        self.index = 0
        self.reopened = False
        self.started = False
        self.speaking = False
        self.first = None
        self.frames = 0

    def check_input_settings(self, **kwargs):
        pass

    @contextmanager
    def InputStream(self, callback, **kwargs):
        if self.speaking:
            raise RuntimeError("retorno indevido")
        if self.started:
            self.reopened = True
        self.started = True
        self.callback = callback
        yield self

    @property
    def active(self):
        import numpy as np
        pcm = np.zeros((FRAME, 1), dtype="float32")
        piece = self.samples[self.index:self.index+FRAME]
        if not self.reopened and len(piece):
            pcm[:len(piece), 0] = piece
        else:
            time.sleep(FRAME / RATE)
        self.callback(pcm, FRAME, None, SimpleNamespace(input_overflow=False))
        self.index += FRAME
        return True

    def OutputStream(self, **kwargs):
        return self

    def start(self):
        self.speaking = True

    def write(self, block):
        self.first = self.first or time.perf_counter()
        self.frames += len(block)

    def close(self):
        self.speaking = False

    abort = stop = close


@contextmanager
def simulated_device(dev):
    # Preserva os módulos nativos carregados pela transcrição entre turnos.
    before = sys.modules.get("sounddevice")
    sys.modules["sounddevice"] = dev
    try:
        yield
    finally:
        if before is None:
            sys.modules.pop("sounddevice", None)
        else:
            sys.modules["sounddevice"] = before


def run_turn(cfg, session, samples):
    dev = AudioEmMemoria(samples)
    result = dict(progressiva=cfg.voice_progressive)
    inbox = queue.Queue()
    with simulated_device(dev):
        voice = VoiceSession(ROOT, cfg, lambda name, data: inbox.put((name, data)))
        voice.start()
        try:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                try:
                    key, value = inbox.get(timeout=1)
                except queue.Empty:
                    continue
                if key == "voice_text":
                    if "tipo" in result:
                        raise RuntimeError("mensagem duplicada")
                    if getattr(session, "show_synthetic", False):
                        print("Texto sintetico reconhecido:", ascii(value), flush=True)
                    core = Conversation(session)
                    turn = core.reserve()
                    voice.begin_response(turn.generation_id)
                    for event in core.events(value, voice=True, turn=turn):
                        if event.kind == "chunk":
                            voice.feed(turn.generation_id, event.data)
                        if event.kind == "first_sentence":
                            result["primeira_frase_s"] = event.data
                        if event.kind != "done":
                            continue
                        result.update(tipo="qwen" if event.data.stats.output_tokens else "local",
                                      geracao_s=event.data.total_s, tokens=event.data.stats.output_tokens)
                    if "tipo" not in result:
                        raise RuntimeError("sem resposta")
                    result["antes_do_fim"] = dev.first is not None
                    voice.finish_response(turn.generation_id)
                elif key == "voice_metrics":
                    result.update(value)
                elif key == "voice_error":
                    raise RuntimeError(value)
                elif key == "voice_state" and value == "ouvindo" and dev.reopened:
                    if not dev.frames:
                        raise RuntimeError("nenhum áudio sintetizado")
                    result["estado"] = "ok"
                    return result
            raise TimeoutError("turno sem conclusão")
        finally:
            voice.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--real", action="store_true", required=True)
    parser.add_argument("--pares", type=int, default=2)
    parser.add_argument("--saida", type=Path, required=True)
    parser.add_argument("--curta-bateria", action="store_true",
                        help="permitir no máximo quatro pares com pelo menos 25% de bateria")
    parser.add_argument("--mostrar", action="store_true", help="mostrar só transcrições da entrada sintética")
    args = parser.parse_args()
    if args.curta_bateria and args.pares > 4:
        parser.error("Escolha até quatro pares em bateria.")
    if args.saida.exists() or not 1 <= args.pares <= 30:
        parser.error("Escolha arquivo novo e 1 a 30 pares.")
    import numpy as np
    import psutil
    cfg = replace(config.load(ROOT / "config.json"), base_memory_enabled=False, traces_enabled=False,
                  chats_save=False, voice_tts="maria", voice_stt="base", seed=45)
    persona = personality.load_persona(ROOT / cfg.persona_file)
    client = OllamaClient(cfg)
    if client.running_models() or psutil.virtual_memory().available < 3.7 * 2**30:
        raise RuntimeError("Ollama em uso ou pouca memória disponível. Ensaio adiado.")
    cache = {}
    rows = []
    try:
        for i in range(args.pares):
            prompt = PROMPTS[i % len(PROMPTS)]
            if prompt not in cache:
                pcm, sr = synthesize(prompt, "maria", ROOT)
                cache[prompt] = np.interp(np.arange(0, len(pcm), sr/RATE),
                                          np.arange(len(pcm)), pcm).astype("float32")
            for progressive in ((True, False) if i % 2 == 0 else (False, True)):
                battery = psutil.sensors_battery()
                on_battery = bool(battery and not battery.power_plugged)
                if ((on_battery and (not args.curta_bateria or battery.percent < 25))
                        or psutil.virtual_memory().available < 1.25*2**30):
                    raise SystemExit("Ensaio interrompido por energia ou memória.")
                options = replace(cfg, voice_progressive=progressive)
                session = ChatSession(options, persona, ROOT)
                session.show_synthetic = args.mostrar
                preload = time.monotonic()
                session.warm_up()
                warm_s = time.monotonic() - preload
                try:
                    row = run_turn(options, session, cache[prompt])
                except Exception as exc:
                    row = dict(estado=type(exc).__name__, progressiva=progressive)
                rows.append(dict(par=i+1, bateria=on_battery, preparo_s=warm_s, **row))
                print(i+1, row, flush=True)
                if row["estado"] != "ok":
                    raise SystemExit("Revise a falha antes de repetir.")
    finally:
        client.unload_model()
        summary = {}
        for progressive in (True, False):
            for origin in ("qwen", "local"):
                valid = [r for r in rows if r["progressiva"] == progressive
                         and r.get("tipo") == origin and "fala_ate_audio_s" in r]
                times = sorted(r["fala_ate_audio_s"] for r in valid)
                if times:
                    summary[f"{origin}_{progressive}"] = dict(n=len(times), mediana=median(times),
                        minimo=times[0], maximo=times[-1], p90=times[math.ceil(.9 * len(times))-1])
        with args.saida.open("x", encoding="utf-8") as fp:
            json.dump(dict(amostras=rows, fim_fala_ate_primeiro_pcm_s=summary), fp, indent=2)
        print(summary)


if __name__ == "__main__":
    main()
