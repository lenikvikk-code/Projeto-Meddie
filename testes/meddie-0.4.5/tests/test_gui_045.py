"""Integra Tk real e persistência temporária com modelo e microfone simulados."""
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from maddie import config, chats


class AppTests(unittest.TestCase):
    def setUp(self):
        try:
            from maddie import gui
            import tkinter as tk
        except ImportError:
            self.skipTest("Tk não instalado")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("Tela indisponível")
        self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda cls, err, tb: self.errors.append(str(err))
        self.enterContext(patch.object(gui, "DesktopIntegration"))
        self.enterContext(patch.object(gui.MaddieApp, "_tray_diagnostic", lambda app: None))
        self.enterContext(patch.object(gui.MaddieApp, "_prepare_worker", lambda app: None))
        cfg = config.replace(config.Config(), chats_save=True, traces_enabled=False, base_memory_enabled=False)
        self.app = gui.MaddieApp(self.root, cfg, "Persona de teste", Path(self.tmp.name))
        self.addCleanup(self.cleanup_app)
        self.root.update()
        self.enterContext(patch.object(self.app.client, "chat_stream", self.stream))

    def cleanup_app(self):
        if not self.app.closing:
            self.app._on_close()
        self.assertFalse(self.errors, self.errors)
        self.assertNotIn("Erro de interface", self.app.metrics)

    @staticmethod
    def stream(messages, cancelled, stats, **kwargs):
        stats.output_tokens = 5
        stats.done_reason = "length"
        yield "Olá. "
        yield "Concluí."

    def wait_for(self, predicate):
        deadline = time.monotonic() + 4
        while not predicate() and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.assertTrue(predicate(), self.app.metrics)

    def test_queue_edit_cancel_and_completion(self):
        a = self.app
        a.entry.insert("1.0", "rascunho")
        a._send()
        self.assertEqual(a.pending, "rascunho")
        self.assertFalse(a.transcript)
        a._edit_pending()
        self.assertIsNone(a.pending)
        self.assertEqual(a.entry.get("1.0", "end-1c"), "rascunho")
        a._send()
        a._cancel_pending()
        a._submit_text("oi")
        a._handle_event("ready", True)
        a._note("aviso", transient=True)
        self.wait_for(lambda: a.state == "disponivel")
        self.assertTrue(a.can_continue)
        self.assertEqual(a._last_reply_text(), "Olá. Concluí.")
        self.assertIn("aviso", a.chat.get("1.0", "end"))
        self.wait_for(lambda: len(a._visible_entries) == 2)
        self.assertIsNone(a._visible_entries[0])
        a._on_close()
        self.assertEqual([e["text"] for e in chats.read_document(a.chat_path)["mensagens"]],
                         ["oi", "Olá. Concluí."])

    def test_voice_bridge_no_devices(self):
        a = self.app
        a._handle_event("ready", False)
        voice = self.enterContext(patch("maddie.voice.VoiceSession"))
        a._toggle_voice()
        token = a.voice_token
        a._voice_event(token, "voice_text", "Uma frase")
        self.wait_for(lambda: a.state == "disponivel")
        engine = voice.return_value
        self.assertEqual(engine.feed.call_count, 2)
        engine.finish_response.assert_called_once()
        a._mute_voice()
        engine.mute.assert_called_once_with(True)
        a._stop()
        engine.cancel.assert_called_once()
        a._leave_voice()
        engine.stop.assert_called_once()
        a._voice_event(token, "voice_text", "evento atrasado")
        self.assertEqual(len(a.session.memory), 1)
        self.assertIsNone(a.voice)
        a._submit_text("2+2")
        self.wait_for(lambda: a.state == "disponivel")
        self.assertEqual(len(a.session.memory), 2)

    def test_close_with_active_animation(self):
        a = self.app
        a._handle_event("ready", False)
        voice = self.enterContext(patch("maddie.voice.VoiceSession"))
        self.root.attributes("-alpha", 0.0)
        self.root.deiconify()
        self.root.update()
        a._toggle_voice()
        self.root.update()
        self.assertTrue(a.voice_view.active)
        a.voice_view.after(5000, lambda: self.fail("Temporizador órfão"))
        a._on_close()
        voice.return_value.stop.assert_called_once()

    def test_close_after_completed_reply(self):
        a = self.app
        a._handle_event("ready", False)
        a._submit_text("mensagem")
        a._generation_worker.join(2)
        a._on_close()
        self.assertEqual(chats.read_document(a.chat_path)["mensagens"][-1]["text"], "Olá. Concluí.")

    def test_local_when_offline(self):
        a = self.app
        a._handle_event("unavailable", "indisponível")
        a._submit_text("3 * 5")
        self.wait_for(lambda: a.state == "indisponivel")
        self.assertEqual(a.transcript[-1]["text"], "15")

    def test_warmup_change(self):
        a = self.app
        a.apply_config(config.replace(a.cfg, num_thread=4))
        self.assertTrue(a._prepare_stop.is_set())
        a._handle_event("prepared_cancel", None)
        self.assertEqual(a.cfg.num_thread, 4)
        self.assertTrue(a.preparing)

