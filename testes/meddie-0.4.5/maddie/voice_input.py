"""Captura limitada em RAM, detecção Silero por janela e reconhecimento local."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Queue, Full
from threading import Event
from time import perf_counter
import re

RATE = 16000
FRAME = 512
FRAME_MS = FRAME * 1000 // RATE
PRE_ROLL = (300 + FRAME_MS - 1) // FRAME_MS
TRIGGER = 3
MIN_SPEECH = 6
MAX_FRAMES = 180 * RATE // FRAME
BLOCK_FRAMES = 12 * RATE // FRAME
OVERLAP_FRAMES = 25  # 800 ms


@dataclass
class AudioBlock:
    samples: object
    final: bool
    limit: bool = False
    capture_s: float = 0.0
    end_s: float = 0.0
    closed_s: float = 0.0


class Silero:
    """Adaptador com estado para a rede v6 incluída em faster-whisper 1.2.1."""

    def __init__(self):
        from faster_whisper.vad import get_vad_model

        self.session = get_vad_model().session
        self.reset()

    def reset(self):
        import numpy as np

        self.h = np.zeros((1, 1, 128), dtype="float32")
        self.c = np.zeros_like(self.h)
        self.window = np.zeros((1, 64 + FRAME), dtype="float32")

    def __call__(self, samples):
        self.window[0, 64:] = samples
        score, self.h, self.c = self.session.run(
            None, {"input": self.window, "h": self.h, "c": self.c}
        )
        self.window[0, :64] = samples[-64:]
        return float(score.flat[0])


class Recognizer:
    def __init__(self, base_dir: Path, cfg):
        from faster_whisper import WhisperModel

        path = Path(base_dir) / "models" / f"whisper-{cfg.voice_stt}"
        if not (path / "model.bin").is_file() or not (path / "tokenizer.json").is_file():
            raise FileNotFoundError("Modelo de voz incompleto.")
        self.model = WhisperModel(
            str(path), device="cpu", compute_type="int8", cpu_threads=cfg.voice_threads,
            num_workers=1, local_files_only=True,
        )

    def transcribe(self, samples, hotwords="Lenik, Meddie, que horas são?"):
        parts, _ = self.model.transcribe(
            samples, language="pt", beam_size=1, temperature=0.0, condition_on_previous_text=False,
            vad_filter=False, without_timestamps=True, no_speech_threshold=0.6, hotwords=hotwords,
        )
        return " ".join(p.text.strip() for p in parts if p.text.strip())


def merge_transcript(previous, new):
    """Compara apenas a borda sobreposta. Preserva repetições no interior da frase."""
    words = new.split()
    left = re.findall(r"\w+", previous.casefold())[-6:]
    right = [re.sub(r"\W+", "", w.casefold()) for w in words[:6]]
    for count in range(min(len(left), len(right)), 0, -1):
        if left[-count:] == right[:count]:
            words = words[count:]
            break
    return " ".join([previous, *words]).strip()


def _microphone_frames(sd, abort, finish):
    """O callback só copia amostras. Em falta de 16 kHz, reamostra com o PyAV."""
    import numpy as np

    if abort.is_set():
        return
    incoming = Queue(maxsize=64)
    overflow = Event()

    def receive(data, frames, when, status):
        if status.input_overflow:
            overflow.set()
        try:
            incoming.put_nowait(data[:, 0].copy())
        except Full:
            overflow.set()

    rate = RATE
    resampler = None
    try:
        sd.check_input_settings(channels=1, dtype="float32", samplerate=rate)
    except sd.PortAudioError:
        import av
        rate = int(sd.query_devices(kind="input")["default_samplerate"])
        resampler = av.AudioResampler(format="flt", layout="mono", rate=RATE, frame_size=FRAME)
    with sd.InputStream(samplerate=rate, blocksize=round(rate * FRAME / RATE),
                        channels=1, dtype="float32", callback=receive) as stream:
        while not abort.is_set() and not finish.is_set():
            if overflow.is_set() or not stream.active:
                raise OSError("O fluxo do microfone foi interrompido.")
            try:
                samples = incoming.get(timeout=0.05)
            except Empty:
                continue
            if resampler is None:
                yield samples
                continue
            frame = av.AudioFrame.from_ndarray(samples[None, :], format="flt", layout="mono")
            frame.sample_rate = rate
            for block in resampler.resample(frame):
                yield np.asarray(block.to_ndarray()[0], dtype="float32")


def capture_turn(sd, vad, cfg, abort, finish, emit, blocks):
    """Entrega blocos parciais ao reconhecedor. Fecha o dispositivo antes do evento final."""
    import numpy as np

    vad.reset()
    prior = deque(maxlen=PRE_ROLL + TRIGGER)
    pending = []
    first = True
    sent_block = False
    voiced = 0
    silent = 0
    frames = 0
    last_voice = 0.0
    stream = _microphone_frames(sd, abort, finish)
    try:
        for samples in stream:
            if abort.is_set():
                return
            if first:
                first = False
                emit("voice_state", "ouvindo")
            score = vad(samples)
            if not frames:
                prior.append(samples)
                voiced = voiced + 1 if score >= cfg.voice_threshold else 0
                if voiced < TRIGGER:
                    continue
                pending = list(prior)
                frames = TRIGGER
                last_voice = perf_counter()
                emit("voice_state", "captando")
            else:
                frames += 1
                pending.append(samples)
                if score >= cfg.voice_threshold:
                    voiced += 1
                    silent = 0
                    last_voice = perf_counter()
                else:
                    silent += 1
            # Retém a pausa na contagem do turno sem enviar longos silêncios ao Whisper.
            if silent > 31:
                pending.pop()
            if frames >= MAX_FRAMES or (not cfg.voice_long and silent * FRAME_MS >= cfg.voice_silence_ms):
                break
            if len(pending) >= BLOCK_FRAMES and not silent:
                blocks.put_nowait(AudioBlock(np.concatenate(pending), final=False))
                sent_block = True
                pending = pending[-OVERLAP_FRAMES:]
    finally:
        stream.close()
    if abort.is_set():
        return
    closed = perf_counter()
    if voiced < MIN_SPEECH:
        blocks.put_nowait(AudioBlock(None, final=True))
        return
    trim = max(0, min(silent, 31) - 5)
    if trim:
        pending = pending[:-trim]
    # Só a sobreposição isolada não justifica uma nova inferência.
    tail = np.concatenate(pending) if len(pending) > OVERLAP_FRAMES or not sent_block else None
    blocks.put_nowait(AudioBlock(tail, True, frames >= MAX_FRAMES, frames * FRAME / RATE, last_voice, closed))
