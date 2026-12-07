import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from maddie.attachments import AttachmentError, prepare_attachments


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_reads_utf8_text_and_limits_supported_file_types(self):
        path = self.folder / "anotacoes.txt"
        path.write_text("ação e ideia", encoding="utf-8")

        prepared = prepare_attachments([path])

        self.assertIn('"arquivo": "anotacoes.txt"', prepared.prompt_text)
        self.assertIn("ação e ideia", prepared.prompt_text)
        self.assertEqual(prepared.images, ())

    def test_sends_supported_image_as_base64(self):
        image = b"\xff\xd8\xfffake-jpeg"
        path = self.folder / "foto.jpg"
        path.write_bytes(image)

        prepared = prepare_attachments([path])

        self.assertEqual(base64.b64decode(prepared.images[0]), image)
        self.assertIn("Imagem anexada para análise visual: foto.jpg", prepared.prompt_text)

    def test_respects_image_budget_for_small_context_windows(self):
        first = self.folder / "foto1.jpg"
        second = self.folder / "foto2.jpg"
        first.write_bytes(b"\xff\xd8\xfffirst")
        second.write_bytes(b"\xff\xd8\xffsecond")

        prepared = prepare_attachments([first, second], max_images=1)

        self.assertEqual(len(prepared.images), 1)
        self.assertTrue(any("limite de imagens" in warning for warning in prepared.warnings))

    def test_extracts_text_from_every_pdf_page_without_rendering_text_pages(self):
        import pymupdf

        document = pymupdf.open()
        for page_number in range(1, 8):
            page = document.new_page()
            page.insert_text((72, 72), f"Relatório página {page_number}")
        path = self.folder / "relatorio.pdf"
        document.save(path)
        document.close()

        prepared = prepare_attachments([path])

        for page_number in range(1, 8):
            self.assertIn(f"Relatório página {page_number}", prepared.pdf_text)
        self.assertEqual(prepared.images, ())
        self.assertTrue(prepared.pdf_chunks)

    def test_chunks_long_pdf_text_while_preserving_every_page(self):
        import pymupdf

        document = pymupdf.open()
        for page_number in range(1, 21):
            page = document.new_page()
            page.insert_textbox(
                (36, 36, 550, 780),
                f"MARCADOR-PAGINA-{page_number}\n" + "conteúdo único " * 40,
                fontsize=8,
            )
        path = self.folder / "longo.pdf"
        document.save(path)
        document.close()

        prepared = prepare_attachments([path])

        self.assertGreater(len(prepared.pdf_chunks), 1)
        for page_number in range(1, 21):
            self.assertIn(f"MARCADOR-PAGINA-{page_number}", prepared.pdf_text)
        self.assertTrue(all(len(chunk.text) <= 6_000 for chunk in prepared.pdf_chunks))

        compact_window = prepare_attachments([path], max_text_chars=2_000)

        self.assertTrue(all(len(chunk.text) <= 1_000 for chunk in compact_window.pdf_chunks))

    def test_image_only_pdf_pages_are_rendered_on_demand(self):
        import pymupdf
        from maddie.attachments import render_pdf_page

        document = pymupdf.open()
        page = document.new_page()
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 20, 20), 0)
        pixmap.clear_with(255)
        page.insert_image(page.rect, stream=pixmap.tobytes("png"))
        path = self.folder / "digitalizado.pdf"
        document.save(path)
        document.close()

        prepared = prepare_attachments([path])

        self.assertEqual(len(prepared.pdf_chunks), 1)
        self.assertEqual(prepared.pdf_chunks[0].visual_page, 0)
        self.assertTrue(base64.b64decode(render_pdf_page(prepared.pdf_chunks[0])).startswith(b"\x89PNG"))

    def test_extracts_text_from_powerpoint_slides(self):
        from pptx import Presentation
        from pptx.util import Inches

        presentation = Presentation()
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1))
        box.text = "Plano do projeto"
        path = self.folder / "apresentacao.pptx"
        presentation.save(path)

        prepared = prepare_attachments([path])

        self.assertIn("Plano do projeto", prepared.prompt_text)

    def test_extracts_text_from_word_documents(self):
        from docx import Document

        document = Document()
        document.add_paragraph("Resumo do documento")
        path = self.folder / "resumo.docx"
        document.save(path)

        prepared = prepare_attachments([path])

        self.assertIn("Resumo do documento", prepared.prompt_text)

    def test_rejects_oversized_and_unsupported_files(self):
        path = self.folder / "grande.txt"
        path.write_text("texto", encoding="utf-8")
        with patch("maddie.attachments.MAX_FILE_BYTES", 1):
            with self.assertRaisesRegex(AttachmentError, "20 MB"):
                prepare_attachments([path])
        with self.assertRaisesRegex(AttachmentError, "Formato não suportado"):
            prepare_attachments([self.folder / "arquivo.ppt"])


if __name__ == "__main__":
    unittest.main()
