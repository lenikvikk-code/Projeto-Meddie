"""Gera os cinco trechos de avaliação por voz usando modelos já instalados."""
from __future__ import annotations

import argparse
import sys
import wave
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from maddie.voice_synthesis import Synthesizer

SCRIPT = (
    "Bom dia, Lenik. Dormiu bem ou vamos precisar negociar com o café?",
    "Ah, claro. Porque aparentemente descansar seria fácil demais para você.",
    "Encontrei uma diferença de dois mil e quatrocentos reais entre os dois levantamentos.",
    "Lenik, tem uma inconsistência aqui. Acho melhor conferir antes de continuar.",
    "Talvez você esteja tentando resolver duas coisas diferentes ao mesmo tempo.",
)


def render(voice, model_root, output, threads):
    start = perf_counter()
    engine = Synthesizer(voice, model_root, threads)
    lengths = []
    times = []
    clips = []
    for sentence in SCRIPT:
        before = perf_counter()
        samples, rate = engine(sentence)
        if not clips:
            first = perf_counter() - start
        times.append(perf_counter() - before)
        lengths.append(len(samples) / rate)
        if not np.any(np.abs(samples) > 0.005):
            raise RuntimeError("A amostra está silenciosa.")
        if clips:
            clips.append(np.zeros(round(rate * 0.45), dtype=np.float32))
        clips.append(samples)
    pcm = np.concatenate(clips)
    pcm *= 0.90 / np.max(np.abs(pcm))
    output.mkdir(parents=True, exist_ok=True)
    path = output / f"{voice}.wav"
    with wave.open(str(path.with_suffix(".tmp")), "wb") as out:
        out.setnchannels(1)
        out.setframerate(rate)
        out.setsampwidth(2)
        out.writeframes((pcm * 32767).astype("<i2").tobytes())
    path.with_suffix(".tmp").replace(path)
    print(f"{voice} | {rate} Hz | WAV {len(pcm)/rate:.3f}s | primeira frase com carga {first:.3f}s "
          f"| mediana quente {median(times[1:]):.3f}s | síntese(s) {[round(t, 3) for t in times]} "
          f"| frases(s) {[round(t, 3) for t in lengths]}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raiz", type=Path, default=ROOT, help="Instalação que contém a pasta models")
    parser.add_argument("--destino", type=Path, default=ROOT / "demonstracao" / "vozes")
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--vozes", nargs="+", choices=["maria", "helena", "dora"],
                        default=["maria", "helena", "dora"] if sys.platform == "win32" else ["helena", "dora"])
    args = parser.parse_args()
    for name in args.vozes:
        render(name, args.raiz, args.destino, args.threads)
