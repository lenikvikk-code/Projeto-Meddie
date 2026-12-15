"""Compara reconhecedores em WAVs de demonstração. Não abre dispositivos de áudio."""
from __future__ import annotations

import argparse
import gc
from pathlib import Path
from statistics import median
import sys
from time import perf_counter
from types import SimpleNamespace
import wave

import av
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from maddie.voice_input import FRAME, RATE, Recognizer, Silero


def load_wav(path):
    with wave.open(str(path), "rb") as file:
        if file.getnchannels() != 1 or file.getsampwidth() != 2:
            raise ValueError("A avaliação requer PCM mono de 16 bits.")
        rate = file.getframerate()
        pcm = np.frombuffer(file.readframes(file.getnframes()), dtype="<i2").astype("float32") / 32768
    frame = av.AudioFrame.from_ndarray(pcm[None, :], format="flt", layout="mono")
    frame.sample_rate = rate
    convert = av.AudioResampler(format="flt", layout="mono", rate=RATE, frame_size=FRAME)
    frames = convert.resample(frame) + convert.resample(None)
    return np.concatenate([block.to_ndarray()[0] for block in frames])


def evaluate(root, mode):
    vad = Silero()
    tracks = {}
    for name in ("dora", "helena", "maria"):
        path = ROOT / "demonstracao" / "vozes" / f"{name}.wav"
        if path.is_file():
            pcm = load_wav(path)
            tracks[name] = pcm
            vad.reset()
            values = [vad(pcm[i:i + FRAME]) for i in range(0, len(pcm) - FRAME + 1, FRAME)]
            print(name, "fração de janelas com fala", round(np.mean(np.asarray(values) > .5), 3))
    if not tracks:
        raise FileNotFoundError("Gere os WAVs em demonstracao/vozes antes da avaliação.")
    models = ("base",) if mode == "nomes" else ("tiny", "base", "small")
    for model in models:
        start = perf_counter()
        rec = Recognizer(root, SimpleNamespace(voice_threads=4, voice_stt=model))
        print(model, "carga (s)", round(perf_counter() - start, 3), flush=True)
        times = []
        for name, samples in tracks.items():
            first = samples[:RATE * 5]
            clips = (("início", first), ("controle", samples[-RATE * 5:])) if mode == "nomes" else (
                ("inteiro", samples), ("início", first))
            for label, clip in clips:
                t = perf_counter()
                text = rec.transcribe(clip, hotwords=None if mode == "base" else "Lenik, Meddie")
                elapsed = perf_counter() - t
                print(model, name, label, round(elapsed, 3), text, flush=True)
                if label == "início":
                    times.append(elapsed)
        print("Mediana para trechos de 5 s", round(median(times), 3), flush=True)
        del rec
        gc.collect()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raiz", type=Path, default=ROOT, help="Instalação com a pasta models")
    parser.add_argument("--modo", choices=["base", "nomes"], default="base",
                        help="base compara os três tamanhos sem dica, nomes compara início e final com dica")
    args = parser.parse_args()
    evaluate(args.raiz, args.modo)
