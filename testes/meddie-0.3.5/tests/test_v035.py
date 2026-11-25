"""Testes da 0.3.5: busca BM25, leitura de arquivos, ferramentas por regra e registro de métricas."""

import json
import tempfile
import unittest
import zipfile
from datetime import timedelta
from fractions import Fraction
from pathlib import Path

from maddie import config
from maddie.context import NOTE_PREFIX, has_time_note, with_time_note
from maddie.documents import Document, DocumentError, load_document, split_chunks
from maddie.memory_store import FactStore
from maddie.retrieval import BM25Index, tokenize
from maddie.tools import (CalculatorTool, KnowledgeTool, MemorySearchTool, Tool, ToolRegistry, evaluate,
                          find_calculations, format_number, parse_number)
from maddie.traces import TraceLog, read_all
from tests.test_engine import T0, make


def calc(text):
    return find_calculations(text)


class RetrievalTests(unittest.TestCase):
    def test_tokenize_strips_accents_stopwords_and_stems(self):
        self.assertEqual(tokenize("Os contratos não são para você"), ["contra"])
        self.assertEqual(tokenize("contratual 2026"), ["contra", "2026"])

    def test_search_ranks_relevant_first_and_respects_exclude(self):
        idx = BM25Index(["o gato dorme no sofá", "prazo de pagamento do contrato: 30 dias",
                         "o contrato foi assinado em março"])
        hits = [i for i, _ in idx.search("qual o prazo de pagamento?", k=2)]
        self.assertEqual(hits[0], 1)
        self.assertNotIn(0, hits)
        self.assertEqual([i for i, _ in idx.search("contrato", k=5, exclude={1})], [2])
        self.assertEqual(idx.search("xilofone", k=3), [])
        self.assertEqual(BM25Index([]).search("nada"), [])


class CalculatorTests(unittest.TestCase):
    def test_numbers_in_brazilian_format(self):
        self.assertEqual(parse_number("1.234,56"), Fraction("1234.56"))
        self.assertEqual(parse_number("1.500"), 1500)
        self.assertEqual(parse_number("2.5"), Fraction("2.5"))
        self.assertEqual(parse_number("3,5"), Fraction("3.5"))

    def test_evaluate_is_exact(self):
        self.assertEqual(evaluate("0,1 + 0,2"), Fraction("0.3"))
        self.assertEqual(evaluate("2 + 3 * 4"), 14)
        self.assertEqual(evaluate("(2 + 3) * 4"), 20)
        self.assertEqual(evaluate("2 ^ 3 ^ 2"), 512)
        self.assertEqual(evaluate("-3 + 5"), 2)
        self.assertIsNone(evaluate("10 / 0"))
        self.assertIsNone(evaluate("9 ^ 999"))
        self.assertIsNone(evaluate("(2 + 3"))

    def test_format(self):
        self.assertEqual(format_number(Fraction(1825394)), "1.825.394")
        self.assertEqual(format_number(Fraction(1024)), "1024")
        self.assertEqual(format_number(Fraction("-15120.5")), "-15.120,5")
        self.assertEqual(format_number(Fraction("1238.06")), "1238,06")
        self.assertEqual(format_number(Fraction(10, 3)), "≈ 3,333333")
        self.assertEqual(format_number(Fraction(-5, 2)), "-2,5")

    def test_finds_real_calculations(self):
        self.assertEqual(calc("quanto é 4729 * 386?"), [("4729 * 386", "1.825.394")])
        self.assertEqual(calc("15% de 200"), [("15% de 200", "30")])
        self.assertEqual(calc("30% de R$ 1.500,00"), [("30% de R$ 1.500,00", "450")])
        self.assertEqual(calc("some 1.234,56 + 3,5 pra mim"), [("1.234,56 + 3,5", "1238,06")])
        self.assertEqual(calc("2^10 e (3+4)*2"), [("2^10", "1024"), ("(3+4)*2", "14")])
        self.assertEqual(calc("quanto é 12 x 12"), [("12 x 12", "144")])
        self.assertEqual(calc("quanto é 10/4"), [("10/4", "2,5")])
        self.assertEqual(calc("10 / 3 = ?"), [("10 / 3", "≈ 3,333333")])
        self.assertEqual(calc("quanto dá 100 - 37?"), [("100 - 37", "63")])

    def test_ignores_what_is_not_a_calculation(self):
        for text in ("hoje é 14/11/2026", "quanto falta até 25/12?", "meu telefone é 3333-4444",
                     "tela 1920x1080", "comprei 3 caixas", "C++ e 5+ anos", "versão 1.2.3",
                     "de 10-12 pessoas", "o código da sala é 8153", "divida 10/0",
                     "Tenho quatro caixas com seis objetos em cada.", "nasci em 03/05/1990"):
            with self.subTest(text=text):
                self.assertEqual(calc(text), [])

    def test_tool_note(self):
        res = CalculatorTool().run("quanto é 7 * 8?", [])
        self.assertEqual(res.note, f"{NOTE_PREFIX} conta feita pela calculadora da aplicação: 7 * 8 = 56]")
        self.assertIsNone(CalculatorTool().run("oi, tudo bem?", []))


class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_split_chunks_respects_size_and_keeps_text(self):
        text = "\n\n".join(f"Parágrafo {i}. " + "palavra " * 40 for i in range(12))
        chunks = split_chunks(text, 500)
        self.assertGreater(len(chunks), 5)
        self.assertTrue(all(len(c) <= 500 for c in chunks))
        self.assertEqual("".join("".join(chunks).split()), "".join(text.split()))
        giant = "x" * 2500
        self.assertTrue(all(len(c) <= 500 for c in split_chunks(giant, 500)))

    def test_load_text_utf8_and_cp1252(self):
        (self.dir / "a.txt").write_text("Reunião às 10h.\n\nPauta: orçamento.", encoding="utf-8")
        (self.dir / "b.txt").write_bytes("Reunião às 10h.".encode("cp1252"))
        self.assertIn("Reunião", load_document(self.dir / "a.txt").chunks[0])
        self.assertIn("Reunião", load_document(self.dir / "b.txt").chunks[0])

    def test_load_docx(self):
        xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
               '<w:p><w:r><w:t>Cláusula primeira.</w:t></w:r></w:p>'
               '<w:p><w:r><w:t>Prazo de </w:t></w:r><w:r><w:t>30 dias.</w:t></w:r></w:p></w:body></w:document>')
        with zipfile.ZipFile(self.dir / "c.docx", "w") as z:
            z.writestr("word/document.xml", xml)
        doc = load_document(self.dir / "c.docx")
        self.assertEqual(doc.chunks, ["Cláusula primeira.\n\nPrazo de 30 dias."])

    def test_errors_are_readable(self):
        (self.dir / "vazio.txt").write_text("  \n", encoding="utf-8")
        (self.dir / "x.exe").write_bytes(b"MZ")
        (self.dir / "ruim.docx").write_bytes(b"nao e zip")
        for name in ("vazio.txt", "x.exe", "ruim.docx", "nao_existe.txt"):
            with self.subTest(name=name), self.assertRaises(DocumentError):
                load_document(self.dir / name)


def sample_doc():
    return Document("contrato.txt", "contrato.txt",
                    ["CLÁUSULA 1. O objeto é a reforma do telhado da escola.",
                     "CLÁUSULA 2. O prazo de execução é de 45 dias corridos.",
                     "CLÁUSULA 3. O pagamento será em três parcelas iguais.",
                     "CLÁUSULA 4. A multa por atraso é de 2% ao mês."], 200)


class KnowledgeToolTests(unittest.TestCase):
    def test_picks_relevant_chunk_and_never_repeats(self):
        doc = sample_doc()
        tool = KnowledgeTool(lambda: doc, lambda: 2)
        res = tool.run("qual é a multa por atraso?", [])
        self.assertIn('[Aplicação: trecho 4 de 4 do arquivo "contrato.txt"]\n<<<\nCLÁUSULA 4.', res.note)
        self.assertEqual(res.label, "arquivo: trecho 4 de 4")
        self.assertIsNone(tool.run("qual é a multa por atraso?", [res.note + "\npergunta"]))

    def test_generic_request_gets_the_beginning(self):
        doc = sample_doc()
        tool = KnowledgeTool(lambda: doc, lambda: 2)
        res = tool.run("resuma o arquivo", [])
        self.assertEqual(res.label, "arquivo: trechos 1 e 2 de 4")
        res2 = tool.run("continue o resumo do arquivo", [res.note])
        self.assertEqual(res2.label, "arquivo: trechos 3 e 4 de 4")

    def test_silent_without_document_or_relation(self):
        self.assertIsNone(KnowledgeTool(lambda: None, lambda: 2).run("resuma o arquivo", []))
        self.assertIsNone(KnowledgeTool(sample_doc, lambda: 2).run("bom dia!", []))


class RegistryTests(unittest.TestCase):
    def test_broken_tool_does_not_break_the_others(self):
        class Broken(Tool):
            name = "quebrada"

            def run(self, text, history):
                raise RuntimeError("defeito")

        reg = ToolRegistry()
        reg.register(Broken())
        reg.register(CalculatorTool())
        res = reg.run("2 + 2", [])
        self.assertEqual([r.tool for r in res], ["calculadora"])
        self.assertEqual(reg.last_errors[0][0], "quebrada")
        self.assertEqual(reg.run("2 + 2", [], enabled=lambda n: False), [])


class EngineToolsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_calculator_note_goes_to_model_and_stays_in_history(self):
        s, c = make(self.tmp.name)
        c.script = ["Dá 1.825.394.", "ok"]
        list(s.reply("quanto é 4729 * 386?", now=T0))
        sent = c.calls[0]["messages"][-1]["content"]
        self.assertTrue(has_time_note(sent))
        self.assertIn("calculadora da aplicação: 4729 * 386 = 1.825.394]\nquanto é 4729 * 386?", sent)
        self.assertEqual(s.last.tools, ["calculadora"])
        self.assertEqual(s.memory.exchanges(), [("quanto é 4729 * 386?", "Dá 1.825.394.")])  # tela sem nota
        list(s.reply("valeu", now=T0 + timedelta(minutes=1)))
        self.assertEqual(c.calls[1]["messages"][1]["content"], sent)  # cache: reenviado byte a byte
        self.assertEqual(s.last.tools, [])

    def test_tool_note_without_time_note_does_not_reset_clock(self):
        s, c = make(self.tmp.name)
        c.script = ["a", "b", "c"]
        list(s.reply("oi", now=T0))
        list(s.reply("some 2 + 2", now=T0 + timedelta(minutes=1)))
        sent = c.calls[1]["messages"][-1]["content"]
        self.assertTrue(sent.startswith(NOTE_PREFIX + " conta feita"))
        self.assertFalse(has_time_note(sent))
        s.pop_last()
        list(s.reply("legal", now=T0 + timedelta(minutes=2)))
        self.assertEqual(c.calls[2]["messages"][-1]["content"], "legal")  # sem nota de hora nova

    def test_has_time_note(self):
        self.assertTrue(has_time_note(with_time_note("oi", T0)))
        self.assertFalse(has_time_note("[Aplicação: conta feita pela calculadora da aplicação: 1 + 1 = 2]\noi"))

    def test_tools_can_be_switched_off(self):
        s, c = make(self.tmp.name, tool_calculator=False)
        list(s.reply("2 + 2", now=T0))
        self.assertNotIn("calculadora", c.calls[0]["messages"][-1]["content"])

    def test_document_chunks_enter_once_and_budget_shrinks(self):
        s, c = make(self.tmp.name)
        before = s.memory.max_tokens
        s.attach_document(sample_doc())
        self.assertLessEqual(s.memory.max_tokens, before)
        list(s.reply("qual o prazo de execução?", now=T0))
        sent = c.calls[0]["messages"][-1]["content"]
        self.assertIn("CLÁUSULA 2. O prazo de execução é de 45 dias corridos.", sent)
        self.assertTrue(sent.endswith(">>>\nqual o prazo de execução?"))
        self.assertEqual(s.last.tools, ["arquivo: trecho 2 de 4"])
        list(s.reply("repete: qual o prazo de execução?", now=T0 + timedelta(minutes=1)))
        self.assertNotIn("CLÁUSULA", c.calls[1]["messages"][-1]["content"])   # já está na conversa
        self.assertEqual(s.last.tools, [])
        s.clear()                                    # conversa nova: o arquivo continua anexado
        list(s.reply("qual o prazo de execução?", now=T0))
        self.assertIn("CLÁUSULA 2.", c.calls[2]["messages"][-1]["content"])
        s.detach_document()
        self.assertEqual(s.memory.max_tokens, before)

    def test_summary_and_extraction_do_not_see_file_chunks(self):
        s, c = make(self.tmp.name)
        s.attach_document(sample_doc())
        list(s.reply("qual o prazo de execução?", now=T0))
        self.assertEqual(s.memory.user_texts(), ["qual o prazo de execução?"])
        self.assertNotIn("CLÁUSULA", " ".join(u + a for u, a in s.memory.visible_pairs()))


class MemorySearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _store(self):
        store = FactStore(Path(self.tmp.name) / "memoria" / "memoria_base.json", 60)
        store.add("identidade", "O usuário se chama Rafael.", origem="manual")
        store.add("preferencias", "O usuário prefere respostas curtas.", origem="manual")
        store.add("pessoas", "O usuário tem uma cachorra chamada Pipoca.", origem="manual")
        store.add("contexto", "O usuário está reformando a cozinha.", origem="manual")
        store.add("contexto", "O usuário estuda violão às quintas.", origem="manual")
        store.save()
        return store

    def test_split_keeps_identity_and_preferences_in_prompt(self):
        store = self._store()
        core, extra = store.split_for_prompt(2)
        self.assertEqual({f["categoria"] for f in core}, {"identidade", "preferencias"})
        self.assertEqual(len(extra), 3)
        self.assertEqual(store.split_for_prompt(None), (store.facts, []))
        self.assertEqual(store.split_for_prompt(10)[1], [])
        self.assertNotIn("Pipoca", store.prompt_block(2))
        self.assertIn("Pipoca", store.prompt_block())

    def test_engine_brings_extra_fact_only_when_relevant(self):
        self._store()
        s, c = make(self.tmp.name, base_memory_enabled=True, base_memory_prompt_max_facts=2)
        self.assertIn("Rafael", s.system_prompt)
        self.assertNotIn("Pipoca", s.system_prompt)
        c.script = ["a", "b", "c"]
        list(s.reply("bom dia", now=T0))
        self.assertNotIn("Pipoca", c.calls[0]["messages"][-1]["content"])
        list(s.reply("como está minha cachorra?", now=T0 + timedelta(minutes=1)))
        sent = c.calls[1]["messages"][-1]["content"]
        self.assertIn("lembrança de conversas anteriores, guardada pela aplicação: "
                      "O usuário tem uma cachorra chamada Pipoca]", sent)
        self.assertEqual(s.last.tools, ["memória: 1 fato"])
        list(s.reply("e a cachorra come bem?", now=T0 + timedelta(minutes=2)))
        self.assertEqual(c.calls[2]["messages"][-1]["content"], "e a cachorra come bem?")  # já está na conversa

    def test_all_facts_fit_means_no_search(self):
        self._store()
        s, c = make(self.tmp.name, base_memory_enabled=True)
        self.assertIn("Pipoca", s.system_prompt)
        list(s.reply("como está minha cachorra?", now=T0))
        self.assertEqual(s.last.tools, [])
        tool = MemorySearchTool(lambda: [])
        self.assertIsNone(tool.run("cachorra", []))


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_trace_has_numbers_and_no_text(self):
        s, c = make(self.tmp.name)
        c.script = ["Resposta secreta."]
        list(s.reply("mensagem secreta: 2 + 2", now=T0))
        path = Path(self.tmp.name) / "registros" / "metricas.jsonl"
        rows = read_all(path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["tipo"], "resposta")
        self.assertEqual(rows[0]["ferramentas"], ["calculadora"])
        self.assertTrue(rows[0]["nota_hora"])
        raw = path.read_text(encoding="utf-8")
        self.assertNotIn("secreta", raw)
        json.loads(raw.splitlines()[0])

    def test_trace_off_writes_nothing(self):
        s, c = make(self.tmp.name, traces_enabled=False)
        list(s.reply("oi", now=T0))
        self.assertFalse((Path(self.tmp.name) / "registros").exists())

    def test_write_failure_is_swallowed(self):
        blocker = Path(self.tmp.name) / "arquivo"
        blocker.write_text("x", encoding="utf-8")
        log = TraceLog(blocker / "sub" / "m.jsonl")
        log.write("resposta", total_s=1.0)
        self.assertTrue(log.last_error)


class ConfigV035Tests(unittest.TestCase):
    def test_roundtrip_and_old_config_still_loads(self):
        cfg = config.replace(config.Config(), tool_calculator=False, knowledge_top_k=3,
                             knowledge_chunk_chars=800, traces_enabled=False, base_memory_prompt_max_facts=12)
        self.assertEqual(config.from_dict(config.to_dict(cfg)), cfg)
        old = {"model": {"name": "qwen3.5:4b"}, "base_memory": {"enabled": True}}   # config da 0.3.0
        loaded = config.from_dict(old)
        self.assertTrue(loaded.tool_calculator and loaded.tool_knowledge and loaded.traces_enabled)

    def test_limits(self):
        for bad in ({"tools": {"knowledge_top_k": 0}}, {"tools": {"knowledge_chunk_chars": 50}},
                    {"tools": {"knowledge_top_k": 5, "knowledge_chunk_chars": 1000}},
                    {"traces": {"file": "../fora.jsonl"}}):
            with self.subTest(bad=bad), self.assertRaises(config.ConfigError):
                config.from_dict(bad)


if __name__ == "__main__":
    unittest.main()
