"""Ensaios de voz com dispositivos e motores simulados, sem captar som."""
import sys
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from queue import Queue
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from maddie.config import Config
from maddie.voice import VoiceSession
from maddie.voice_input import AudioBlock, FRAME, MAX_FRAMES, capture_turn, merge_transcript

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "exige a opção de voz")
class TurnTests(unittest.TestCase):
    def run_turn(self, scores, long=False):
        messages = []
        blocks = Queue()
        vad = Mock(side_effect=scores)

        def source(*args):
            for i in range(len(scores)):
                yield np.full(FRAME, i, dtype="float32")

        with patch("maddie.voice_input._microphone_frames", source):
            capture_turn(None, vad, Config(voice_long=long), Event(), Event(),
                         lambda *e: messages.append(e), blocks)
        return list(blocks.queue), messages

    def test_turn_has_pre_roll_and_tolerates_hesitation(self):
        blocks, events = self.run_turn([0] * 30 + [1] * 10 + [0] * 28 + [1] * 10 + [0] * 60)
        self.assertEqual(len(blocks), 1)
        self.assertTrue(blocks[0].final)
        self.assertEqual(blocks[0].samples[0], 20)
        self.assertEqual(blocks[0].samples[-1], 82)
        self.assertEqual(events, [("voice_state", "ouvindo"), ("voice_state", "captando")])

    def test_silence_and_short_noise_are_rejected(self):
        blocks, _ = self.run_turn([0] * 50 + [1] * 4 + [0] * 60)
        self.assertIsNone(blocks[-1].samples)

    def test_long_mode_does_not_commit_at_silence(self):
        blocks, _ = self.run_turn([1] * 12 + [0] * 140 + [1] * 18, long=True)
        self.assertEqual(blocks[0].samples[-1], 169)
        self.assertEqual(len(blocks), 1)

    def test_limit_retains_tail_and_blocks_overlap(self):
        blocks, events = self.run_turn([1] * (MAX_FRAMES + 4), long=True)
        self.assertTrue(blocks[-1].limit)
        self.assertEqual(sum(b.final for b in blocks), 1)
        self.assertEqual(blocks[-1].samples[-1], MAX_FRAMES - 1)
        self.assertEqual(blocks[0].samples[-1], blocks[1].samples[FRAME * 25 - 1])

    def test_overlap_does_not_repeat_words(self):
        self.assertEqual(merge_transcript("Vejo na obra.", "Na obra, dois pavimentos."),
                         "Vejo na obra. dois pavimentos.")


class FakeOutput:
    def __init__(self, **kwargs):
        self.open = False
        self.aborted = False
        self.written = []
        self.finished = 0

    def start(self):
        self.open = True

    def write(self, samples):
        self.written.append(samples[0])
        time.sleep(0.004)

    def stop(self):
        self.finished = time.monotonic()

    def abort(self):
        self.aborted = True
        self.finished = time.monotonic()

    def close(self):
        self.open = False


class SessionTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.events = []
        self.output = FakeOutput()
        self.speaker = Mock(side_effect=lambda text: ([text] * 200, 1000))
        stack.enter_context(patch.dict(sys.modules, {"sounddevice": SimpleNamespace(OutputStream=lambda **kw: self.output)}))
        stack.enter_context(patch("maddie.voice.Silero"))
        self.stt = stack.enter_context(patch("maddie.voice.Recognizer")).return_value
        stack.enter_context(patch("maddie.voice.Synthesizer", return_value=self.speaker))
        self.capture = stack.enter_context(patch("maddie.voice.capture_turn", side_effect=self.capture_turn))
        self.voice = VoiceSession(Path("."), Config(voice_post_ms=60), self.notify)
        self.addCleanup(self.voice.stop)

    def notify(self, name, value):
        self.events.append((name, value))

    def capture_turn(self, sd, vad, cfg, abort, finish, emit, blocks):
        emit("voice_state", "ouvindo")
        while not abort.wait(.005):
            if finish.is_set():
                blocks.put(AudioBlock([1], False))
                blocks.put(AudioBlock([2], True, closed_s=time.perf_counter()))
                return

    def wait_until(self, predicate):
        deadline = time.monotonic() + 2
        while not predicate() and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertTrue(predicate(), self.events)

    def start(self):
        self.voice.start()
        self.wait_until(lambda: ("voice_state", "ouvindo") in self.events)

    def test_single_message_and_drain_before_resuming(self):
        self.stt.transcribe.side_effect = ["O cálculo", "cálculo de hoje"]
        self.start()
        self.voice.finish_turn()
        self.wait_until(lambda: ("voice_text", "O cálculo de hoje") in self.events)
        self.assertEqual(sum(k == "voice_text" for k, _ in self.events), 1)
        self.voice.begin_response("1")
        self.voice.feed("1", "Bom dia. Vamos")
        self.wait_until(lambda: self.output.open)
        self.assertEqual(self.capture.call_count, 1)
        self.voice.feed("1", " conferir?")
        self.voice.finish_response("1")
        self.wait_until(lambda: self.capture.call_count == 2)
        self.assertFalse(self.output.open)
        self.assertGreaterEqual(time.monotonic() - self.output.finished, .055)
        self.assertEqual(self.output.written[0], "Bom dia.")
        self.assertEqual(self.output.written[-1], "Vamos conferir?")

    def test_manual_stop_aborts_output_and_ignores_old_chunks(self):
        self.speaker.side_effect = lambda text: ([text] * 20000, 1000)
        self.start()
        self.voice.begin_response("antiga")
        self.voice.feed("antiga", "Oi. Outra frase.")
        self.wait_until(lambda: self.output.open)
        self.voice.cancel()
        self.voice.feed("antiga", "Atrasada.")
        self.wait_until(lambda: self.capture.call_count == 2)
        self.assertTrue(self.output.aborted)
        self.assertFalse(self.output.open)

    def test_empty_reply_releases_microphone(self):
        self.start()
        self.voice.begin_response("1")
        self.voice.finish_response("1")
        self.wait_until(lambda: self.capture.call_count == 2)
        self.speaker.assert_not_called()

    def test_failure_keeps_text_and_returns_to_listening(self):
        self.speaker.side_effect = RuntimeError("erro de teste")
        self.start()
        self.voice.begin_response("1")
        self.voice.feed("1", "Bom dia.")
        self.voice.finish_response("1")
        self.wait_until(lambda: self.capture.call_count == 2)
        self.assertTrue(any(k == "voice_error" for k, _ in self.events))

    def test_mute_and_unmute(self):
        self.start()
        self.voice.mute(True)
        self.wait_until(self.voice._mic_closed.is_set)
        self.voice.mute(False)
        self.wait_until(lambda: self.capture.call_count == 2)

    def test_no_device_releases_session(self):
        self.capture.side_effect = OSError("Microfone desconectado")
        self.voice.start()
        self.wait_until(lambda: ("voice_state", "repouso") in self.events)
        self.assertTrue(any(k == "voice_error" for k, _ in self.events))
