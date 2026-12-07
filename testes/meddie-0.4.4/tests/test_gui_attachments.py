import queue
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from maddie.attachments import PdfChunk
from maddie.gui import MaddieApp, _analyze_pdf_chunks
from maddie.ollama_client import TEXT_MODEL, VISION_MODEL


class AttachmentWorkerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def _app(self, model_installed=True):
        app = SimpleNamespace(
            cfg=SimpleNamespace(model=TEXT_MODEL, num_predict=768, num_ctx=16384),
            events=queue.Queue(),
            closing=False,
            cancel_event=threading.Event(),
        )

        class Client:
            loaded = True
            unloaded = []

            def model_installed_named(self, model):
                return model_installed

            def is_loaded(self):
                return self.loaded

            def unload_model_named(self, model):
                self.unloaded.append(model)
                self.loaded = False

        class Session:
            last = "response"
            args = None

            def reply(self, text, **kwargs):
                self.args = (text, kwargs)
                yield "resposta"

        app.client = Client()
        app.session = Session()
        return app

    def _composer(self):
        app = SimpleNamespace(
            root=SimpleNamespace(tk=SimpleNamespace()),
            attachments=[],
            attachments_label=Mock(),
            attachments_bar=Mock(),
            px=lambda value: value,
            pending_attachments=(),
            _temporary_attachment_paths=set(),
            _active_attachment_paths=set(),
            events=queue.Queue(),
            dnd_copy="copy",
            drop_overlay=Mock(),
            _drop_hide_job=None,
        )
        app._add_attachment_paths = lambda paths: MaddieApp._add_attachment_paths(app, paths)
        app._hide_drop_overlay = lambda: MaddieApp._hide_drop_overlay(app)
        return app

    def test_worker_routes_images_to_installed_vision_model(self):
        image = self.folder / "foto.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\nimage")
        app = self._app()

        MaddieApp._chat_worker(app, "Descreva a foto.", attachment_paths=(image,))

        text, kwargs = app.session.args
        self.assertEqual(text, "Descreva a foto.")
        self.assertEqual(kwargs["model"], VISION_MODEL)
        self.assertTrue(kwargs["images"])
        self.assertEqual(app.client.unloaded, [TEXT_MODEL, VISION_MODEL])
        self.assertIn(("done", "response"), list(app.events.queue))

    def test_worker_reports_missing_vision_model(self):
        image = self.folder / "foto.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\nimage")
        app = self._app(model_installed=False)

        MaddieApp._chat_worker(app, "Descreva a foto.", attachment_paths=(image,))

        kind, message = list(app.events.queue)[-1]
        self.assertEqual(kind, "chat_error")
        self.assertIn(f"ollama pull {VISION_MODEL}", message)
        self.assertIsNone(app.session.args)

    def test_pdf_analysis_visits_each_chunk_then_consolidates(self):
        class Client:
            def __init__(self):
                self.prompts = []
                self.models = []

            def chat_once(self, messages, **kwargs):
                self.prompts.append(messages[1]["content"])
                self.models.append(kwargs["model"])
                return "OK"

        chunks = tuple(
            PdfChunk(self.folder / "relatorio.pdf", "relatorio.pdf", page, page,
                     f"Conteúdo exclusivo da página {page}")
            for page in range(1, 8)
        )
        client = Client()
        progress = []

        result = _analyze_pdf_chunks(
            client, chunks, "Encontre os resultados.", max_chars=80,
            model=VISION_MODEL, cancelled=lambda: False, progress=progress.append,
        )

        page_prompts = [prompt for prompt in client.prompts if "Pergunta do usuário:" in prompt]
        self.assertEqual(len(page_prompts), 7)
        for page in range(1, 8):
            self.assertTrue(any(f"página {page}" in prompt for prompt in page_prompts))
        self.assertTrue(any("Consolide fielmente" in prompt for prompt in client.prompts))
        self.assertTrue(all(model == VISION_MODEL for model in client.models))
        self.assertIn("todas as páginas", result)
        self.assertTrue(any("Consolidando leitura" in item for item in progress))

    def test_drop_adds_local_files_to_the_composer(self):
        path = self.folder / "documento.pdf"
        path.write_bytes(b"pdf")
        app = self._composer()
        app.root.tk.splitlist = Mock(return_value=(str(path),))

        result = MaddieApp._on_drop(app, SimpleNamespace(data=str(path)))

        self.assertEqual(result, "copy")
        self.assertEqual(app.attachments, [path])
        app.attachments_label.configure.assert_called_once()
        app.drop_overlay.place_forget.assert_called_once()

    def test_drop_overlay_tracks_enter_leave_and_hide(self):
        app = self._composer()
        app.drop_overlay.winfo_ismapped.return_value = False
        app.root.after = Mock(return_value="hide-job")
        app.root.after_cancel = Mock()

        self.assertEqual(MaddieApp._show_drop_overlay(app), "copy")
        app.drop_overlay.place.assert_called_once_with(relx=0, rely=0, relwidth=1, relheight=1)
        self.assertEqual(MaddieApp._schedule_hide_drop_overlay(app), "copy")
        self.assertEqual(app._drop_hide_job, "hide-job")
        self.assertEqual(MaddieApp._show_drop_overlay(app), "copy")
        app.root.after_cancel.assert_called_once_with("hide-job")
        MaddieApp._hide_drop_overlay(app)
        app.drop_overlay.place_forget.assert_called_once()

    def test_control_v_attaches_clipboard_image_as_png(self):
        from PIL import Image

        app = self._composer()
        with patch("PIL.ImageGrab.grabclipboard", return_value=Image.new("RGB", (4, 4), "red")):
            result = MaddieApp._paste_clipboard(app)

        self.assertEqual(result, "break")
        self.assertEqual(len(app.attachments), 1)
        path = app.attachments[0]
        self.assertTrue(path.name.endswith(".png"))
        self.assertTrue(path.read_bytes().startswith(b"\x89PNG"))
        MaddieApp._discard_temporary_attachment(app, path)
        self.assertFalse(path.exists())

    def test_control_v_leaves_normal_text_paste_untouched(self):
        app = self._composer()
        with patch("PIL.ImageGrab.grabclipboard", return_value=None):
            result = MaddieApp._paste_clipboard(app)

        self.assertIsNone(result)
        self.assertEqual(app.attachments, [])


if __name__ == "__main__":
    unittest.main()
