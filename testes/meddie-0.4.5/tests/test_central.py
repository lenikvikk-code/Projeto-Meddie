import sqlite3
import tempfile
import unittest
from pathlib import Path

from maddie.central import CentralStore
from maddie.obsidian import search_notes


class CentralTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.folder = Path(root.name)
        self.store = CentralStore(self.folder / "central.sqlite3")

    def test_only_the_approved_client_gets_the_snapshot(self):
        task = self.store.approve("Revisar", "O que falta?", "trecho aprovado", "codex")
        self.assertEqual(self.store.list_for("claude"), [])
        self.assertNotIn("context", self.store.list_for("codex")[0])
        self.assertEqual(self.store.read_for("codex", task)["context"], "trecho aprovado")
        with self.assertRaisesRegex(ValueError, "indisponível"):
            self.store.read_for("claude", task)
        with self.assertRaisesRegex(ValueError, "indisponível"):
            self.store.submit("claude", task, "resposta não autorizada")

    def test_two_results_stay_separate_and_revocation_blocks_new_calls(self):
        task = self.store.approve("Comparar", "O que muda?", "", "ambos")
        peer = CentralStore(self.store.path)
        peer.submit("codex", task, "Resposta A")
        self.store.submit("claude", task, "Resposta B")
        peer.submit("codex", task, "Resposta A")  # retry de transporte
        with self.assertRaisesRegex(ValueError, "resultado diferente"):
            peer.submit("codex", task, "resposta substituta")
        self.store.revoke(task)
        self.assertEqual(peer.list_for("codex"), [])
        with self.assertRaisesRegex(ValueError, "indisponível"):
            peer.read_for("claude", task)
        with self.assertRaisesRegex(ValueError, "indisponível"):
            peer.submit("codex", task, "Resposta A")
        _, replies = self.store.local_details(task)
        self.assertEqual({row["agent"]: row["answer"] for row in replies},
                         {"codex": "Resposta A", "claude": "Resposta B"})

    def test_obsidian_search_is_accent_insensitive_and_scoped(self):
        project = self.folder / "Meddie"
        project.mkdir()
        (project / "Processo.md").write_text("---\nprivate: segredo\n---\nTeste de aprovação.\n", encoding="utf-8")
        (self.folder / "Outra nota.md").write_text("aprovação", encoding="utf-8")
        child = project / "Privado"
        child.mkdir()
        (child / "Outra nota.md").write_text("aprovação", encoding="utf-8")
        [hit] = search_notes('aprovacao', project)
        self.assertEqual((hit.note, hit.line), ("Processo.md", 4))
        self.assertIn("Projetos/Meddie/Processo.md, linha 4", hit.citation())
        self.assertEqual(search_notes("segredo", project), [])
        self.assertEqual(search_notes('" )*', project), [])


if __name__ == "__main__":
    unittest.main()
