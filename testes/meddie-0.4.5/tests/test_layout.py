"""Busca, mapeamento de itens e animação sem acesso ao microfone ou ao Ollama."""
from datetime import date
from pathlib import Path
import tkinter as tk
import unittest
from unittest.mock import Mock

from maddie.chats import ChatEntry
from maddie.eyes import VoiceView, _lid
from maddie.layout import LayoutMixin, _grouped


class HistoryLayoutTests(unittest.TestCase):
    def setUp(self):
        self.entries = [
            ChatEntry(Path("a.json"), "Medição I", "2026-12-14T14:20:00", 8, False),
            ChatEntry(Path("b.json"), "Medição II", "2026-12-13T14:20:00", 5, False),
            ChatEntry(Path("c.json"), "Cronograma", "2026-12-09T10:40:00", 3, False),
            ChatEntry(Path("d.json"), "Sem atualização", "", 3, False),
        ]

    def test_groups_dates_with_fallback_for_imports(self):
        results = _grouped(self.entries, "", date(2026, 12, 14))
        self.assertEqual([name for name, _ in results], ["Hoje", "Ontem", "09/12/2026", "Sem data"])

    def test_filter_headers_keep_the_selected_chat_in_the_correct_position(self):
        app = Mock()
        app._resolved = lambda path: path
        app._chat_entries = self.entries
        app.chat_path = self.entries[1].path
        app._chat_query.get.return_value = "  MEDICAO  "
        app.c = {"panel": "#111111", "muted": "#888888"}
        LayoutMixin._render_chat_list(app)
        self.assertEqual(app._visible_entries, [None, self.entries[0], None, self.entries[1]])
        app.chat_list.selection_set.assert_called_once_with(3)
        app._chat_query.get.return_value = "sem resultado"
        LayoutMixin._render_chat_list(app)
        self.assertEqual(app._visible_entries, [None])

    def test_closed_lids_seal_and_corners_stay_fixed(self):
        for point in (0, .1, .5, .9, 1):
            self.assertEqual(_lid(point, 0, True), _lid(point, 0, False))
            self.assertLessEqual(_lid(point, 1, True), _lid(point, 1, False))
        for corner in (0, 1):
            self.assertEqual(_lid(corner, 0, True), _lid(corner, 1.08, False))

    def test_voice_canvas_reuses_items_and_suspends_when_unmapped(self):
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Tk precisa de uma sessão gráfica.")
        self.addCleanup(root.destroy)
        root.attributes("-alpha", 0)
        root.geometry("700x480")
        app = Mock()
        app.px = lambda value: value
        app.font = lambda delta, *style: ("TkDefaultFont", 10+delta, *style)
        app.cfg.animation_quality = "normal"
        voice = VoiceView(root, app)
        voice.show()
        root.update()
        self.assertTrue(voice._job)
        self.assertEqual(len(voice._eyes), 2)
        items = voice.canvas.find_all()
        for eye in voice._eyes:
            eye.draw(.94, .04, 0)
            eye.draw(.4, -.07, -.03)
        self.assertEqual(items, voice.canvas.find_all())
        voice.set_transcript("Texto da conversa")
        self.assertFalse(voice.caption.winfo_manager())
        voice._toggle_transcript()
        self.assertEqual(voice.caption.get("1.0", "end-1c"), "Texto da conversa")
        voice.set_state("captando")
        self.assertIn("Microfone ativo", voice.status["text"])
        voice.set_muted(True)
        self.assertNotIn("Microfone ativo", voice.status["text"])
        root.withdraw()
        root.update()
        self.assertIsNone(voice._job)
        voice.hide()
        self.assertFalse(voice.canvas.find_all())
        self.assertFalse(voice.winfo_manager())



class AdvancedTests(unittest.TestCase):
    def test_profile_roundtrip_and_context_budget(self):
        from maddie import config
        from maddie.advanced import _options, _configured, ANSWERS
        old = config.replace(config.Config(), num_ctx=4096, num_predict=-1,
                             memory_max_tokens=3500, keep_alive="13m")
        self.assertEqual(_configured(old, _options(old)), old)
        for profile, limit in (("rápida", 96), ("natural", 192), ("explicação", 512), ("análise", 1024)):
            options = _options(old)
            options.update(answer_profile=ANSWERS[profile], keep_alive="Permanente")
            cfg = _configured(old, options)
            self.assertEqual((cfg.answer_profile, cfg.num_predict, cfg.keep_alive), (profile, limit, "-1m"))
            self.assertLess(cfg.memory_max_tokens + cfg.num_predict, cfg.num_ctx)

    def test_settings_use_cached_models_and_advanced_persists_explicitly(self):
        from maddie import config
        from maddie.advanced import AdvancedDialog, DiagnosticsDialog, ANSWERS
        from maddie.dialogs import SettingsDialog
        from maddie.layout import THEMES
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Tk precisa de uma sessão gráfica.")
        self.addCleanup(root.destroy)
        errors = []
        root.report_callback_exception = lambda *a: errors.append(a)
        root.attributes("-alpha", 0)
        root.geometry("900x690")
        app = Mock()
        app.root, app.c = root, THEMES["escuro"]
        app.state = "disponivel"
        app.px = lambda n: n
        app.font = lambda delta, *style: ("TkDefaultFont", 10+delta, *style)
        app.cfg = config.replace(config.Config(), answer_profile="natural", num_predict=192)
        app.button = lambda *args, **kw: LayoutMixin.button(app, *args, **kw)
        app.installed_models = ["qwen3:4b", "llm:cloud"]
        app.metrics = {"Modelo carregado": app.cfg.model}
        app.voice_view = VoiceView(root, app)
        app.session.memory.tokens.return_value = 67
        app.session.memory.max_tokens = 800
        root.update()
        dlg = SettingsDialog(app)
        dlg.attributes("-alpha", 0)
        root.update()
        self.assertEqual(dlg._collect(), app.cfg)
        app.client.installed_models.assert_not_called()
        dlg.v["num_predict"].set("96")
        self.assertEqual(dlg._collect().answer_profile, "livre")
        dlg.destroy()
        dlg = AdvancedDialog(app)
        dlg.attributes("-alpha", 0)
        root.update()
        dlg.v["voice_enabled"].set(False)
        dlg._defaults()
        self.assertTrue(dlg.v["voice_enabled"].get())
        self.assertEqual(dlg.v["answer_profile"].get(), ANSWERS["natural"])
        app.apply_config.assert_not_called()
        dlg.v["answer_profile"].set(ANSWERS["análise"])
        dlg._save()
        self.assertEqual(app.apply_config.call_args.args[0].num_predict, 1024)
        dlg = DiagnosticsDialog(app)
        dlg.attributes("-alpha", 0)
        root.update()
        self.assertEqual(dlg.table.set("Modelo carregado", "value"), app.cfg.model)
        self.assertEqual(dlg.table.set("Microfone", "value"), "Desligado")
        self.assertEqual(dlg.table.set("Histórico estimado", "value"), "67 de 800 tokens")
        dlg.destroy()
        self.assertIsNone(dlg._job)
        self.assertFalse(errors)
