"""Ciclo de voz em memória. Exercita a captura real, sem carregar modelos ou drivers."""
from __future__ import annotations

import sys
import time
import unittest
from contextlib import ExitStack, contextmanager
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import patch

from maddie.config import Config
from maddie.voice import VoiceSession
from maddie.voice_input import BLOCK_FRAMES, FRAME, FRAME_MS, OVERLAP_FRAMES, RATE

try:
    import numpy as np
except ImportError:
    np = None


class MemoryDevice:
    """Um callback por consulta de active, sem depender do relógio para gerar PCM."""
    PortAudioError = OSError

    def __init__(self):
        self.frames = 12
        self.failure = None
        self.trace = []
        self.openings = []
        self.played = []
        self.closed_at = 0
        self.reopened = Event()
        self.writing = Event()
        self.allow_write = Event()
        self.allow_write.set()
        self.draining = Event()
        self.allow_close = Event()
        self.allow_close.set()

    def check_input_settings(self, **settings):
        self.settings = settings

    @contextmanager
    def InputStream(self, *, callback, **settings):
        if self.failure == "denied":
            raise PermissionError("detalhe privado do dispositivo")
        self.callback = callback
        self.index = 0
        self.openings.append(time.monotonic())
        self.trace.append("entrada abriu")
        if len(self.openings) > 1:
            self.reopened.set()
        try:
            yield self
        finally:
            self.trace.append("entrada fechou")

    @property
    def active(self):
        # O segundo turno fica à espera, sem reutilizar a fala do primeiro.
        if len(self.openings) == 1 or self.index == 0:
            speech = len(self.openings) == 1 and self.index < self.frames
            pcm = np.full((FRAME, 1), 0.8 if speech else 0.0, dtype="float32")
            status = SimpleNamespace(input_overflow=self.failure == "overflow")
            self.callback(pcm, FRAME, None, status)
            pcm.fill(0)  # O driver reutiliza o buffer assim que o callback devolve.
            self.index += 1
        return True

    def OutputStream(self, **settings):
        return self

    def start(self):
        self.trace.append("saída abriu")

    def write(self, samples):
        self.played.append(float(samples[0]))
        self.writing.set()
        if not self.allow_write.wait(4):
            raise TimeoutError("escrita travada no teste")

    def stop(self):
        self.trace.append("drenando")
        self.draining.set()
        if not self.allow_close.wait(4):
            raise TimeoutError("drenagem travada no teste")

    def abort(self):
        self.trace.append("interrompeu")

    def close(self):
        self.trace.append("saída fechou")
        self.closed_at = time.monotonic()


class SimulatedVad:
    def reset(self):
        pass

    def __call__(self, samples):
        return float(samples[0])


@unittest.skipIf(np is None, "requer NumPy do perfil de voz")
class VoiceLoopTests(unittest.TestCase):
    def setUp(self):
        self.dev = MemoryDevice()
        self.messages = []
        self.parts = []
        self.speech = []
        self.threads = []
        self.text = Event()
        self.idle = Event()
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.dict(sys.modules, {"sounddevice": self.dev}))
        stack.enter_context(patch("maddie.voice.Silero", SimulatedVad))
        recognizer = SimpleNamespace(transcribe=self.transcribe)
        stack.enter_context(patch("maddie.voice.Recognizer", return_value=recognizer))
        stack.enter_context(patch("maddie.voice.Synthesizer", return_value=self.synthesize))
        stack.enter_context(patch("maddie.voice.Thread", self.worker))

    def worker(self, **kwargs):
        thread = Thread(**kwargs)
        self.threads.append(thread)
        return thread

    def transcribe(self, samples):
        self.parts.append(len(samples) // FRAME)
        i = len(self.parts)
        return f"parte{i} parte{i + 1}"

    def synthesize(self, text):
        self.speech.append(text)
        return np.full(60, len(self.speech) / 4, dtype="float32"), 1000

    def notify(self, name, value):
        self.messages.append((name, value))
        if name == "voice_text":
            self.text.set()
        if (name, value) == ("voice_state", "repouso"):
            self.idle.set()

    def start(self, **kwargs):
        self.session = VoiceSession(Path("."), Config(**kwargs), self.notify)
        self.addCleanup(self.shutdown)
        self.session.start()

    def shutdown(self):
        self.session.stop()
        self.dev.allow_write.set()
        self.dev.allow_close.set()
        for thread in self.threads:
            thread.join(3)
            self.assertFalse(thread.is_alive(), thread.name)

    def test_drain_then_default_250ms_before_new_input(self):
        self.dev.allow_close.clear()
        self.start()
        self.assertTrue(self.text.wait(3), self.messages)
        self.session.begin_response("atual")
        self.session.feed("atual", "Primeira frase. Segu")
        self.assertTrue(self.dev.writing.wait(3), self.messages)
        self.session.feed("atual", "nda frase. Última frase.")
        self.session.finish_response("atual")
        self.assertTrue(self.dev.draining.wait(3), self.messages)
        self.assertFalse(self.dev.reopened.is_set())
        self.dev.allow_close.set()
        self.assertTrue(self.dev.reopened.wait(3), self.messages)
        self.assertEqual(self.dev.trace, [
            "entrada abriu", "entrada fechou", "saída abriu",
            "drenando", "saída fechou", "entrada abriu",
        ])
        self.assertGreaterEqual(self.dev.openings[1] - self.dev.closed_at, 0.245)
        self.assertEqual(self.speech, ["Primeira frase.", "Segunda frase.", "Última frase."])
        self.assertEqual(self.dev.played, [0.25] * 3 + [0.50] * 3 + [0.75] * 3)
        self.assertTrue(any(k == "voice_metrics" and "fala_ate_audio_s" in v
                            for k, v in self.messages))

    def test_interrupt_while_device_is_writing(self):
        self.dev.allow_write.clear()
        self.start(voice_post_ms=45)
        self.assertTrue(self.text.wait(3), self.messages)
        self.session.begin_response("cancelada")
        self.session.feed("cancelada", "Primeira frase. Não reproduzir. ")
        self.assertTrue(self.dev.writing.wait(3), self.messages)
        self.session.cancel()
        self.session.feed("cancelada", "Atrasada. ")
        self.session.finish_response("cancelada")
        self.assertFalse(self.dev.reopened.is_set())
        self.dev.allow_write.set()
        self.assertTrue(self.dev.reopened.wait(3), self.messages)
        self.assertEqual(self.dev.played, [0.25])
        self.assertEqual(self.dev.trace[-3:], ["interrompeu", "saída fechou", "entrada abriu"])
        self.assertGreaterEqual(self.dev.openings[1] - self.dev.closed_at, 0.040)

    def test_access_denied_stops_without_leaking_details(self):
        self.dev.failure = "denied"
        self.start()
        self.assertTrue(self.idle.wait(3), self.messages)
        errors = [v for k, v in self.messages if k == "voice_error"]
        self.assertEqual(len(errors), 1)
        self.assertIn("microfone", errors[0])
        self.assertNotIn("privado", str(self.messages))
        self.assertFalse(self.dev.openings)

    def test_overflow_closes_capture_without_sending_partial_text(self):
        self.dev.failure = "overflow"
        self.start()
        self.assertTrue(self.idle.wait(3), self.messages)
        self.assertIn(("voice_state", "erro"), self.messages)
        self.assertEqual(self.dev.trace, ["entrada abriu", "entrada fechou"])
        self.assertFalse(self.text.is_set())

    def assert_duration(self, seconds, expected_blocks):
        self.dev.frames = round(seconds * RATE / FRAME)
        self.start()
        self.assertTrue(self.text.wait(5), self.messages)
        self.assertEqual(self.dev.settings, {"samplerate": RATE, "channels": 1, "dtype": "float32"})
        self.assertEqual(len(self.parts), expected_blocks)
        self.assertTrue(all(size <= BLOCK_FRAMES + 5 for size in self.parts))
        # Inclui cinco quadros finais de silêncio depois de eliminar a sobreposição.
        self.assertEqual(sum(self.parts) - (expected_blocks - 1) * OVERLAP_FRAMES,
                         self.dev.frames + 5)
        text = " ".join(f"parte{i}" for i in range(1, expected_blocks + 2))
        self.assertEqual([v for k, v in self.messages if k == "voice_text"], [text])
        capture = next(v["captura_s"] for k, v in self.messages if k == "voice_metrics")
        self.assertAlmostEqual(capture, seconds + 1.2, delta=2 * FRAME_MS / 1000)
        self.assertEqual(self.dev.trace, ["entrada abriu", "entrada fechou"])

    def test_30_seconds_one_message(self):
        self.assert_duration(30, 3)

    def test_120_seconds_one_message(self):
        self.assert_duration(120, 11)
