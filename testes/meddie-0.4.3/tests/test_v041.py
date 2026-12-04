"""Testes da 0.4.1: registro de métricas, falha de resumo, manutenção ociosa e retomada curta."""

import json
import tempfile
import unittest
from pathlib import Path

from maddie import traces
from tests.test_engine import T0, make

SECRET = "Meu nome secreto é Zuleica e moro na Rua Xpto 123"


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def rows(self, s):
        return traces.read_all(s.traces.path)

    def test_records_numbers_and_never_conversation_text(self):
        s, c = make(self.tmp.name)
        s.warm_up(now=T0)
        c.script = ["Prazer, Zuleica."]
        "".join(s.reply(SECRET, now=T0, queued_s=2.5))
        raw = Path(s.traces.path).read_text(encoding="utf-8")
        self.assertNotIn("Zuleica", raw)
        self.assertNotIn("Xpto", raw)
        kinds = [r["tipo"] for r in self.rows(s)]
        self.assertEqual(kinds, ["preparo", "resposta"])
        resp = self.rows(s)[-1]
        self.assertEqual(resp["fila_s"], 2.5)
        for key in ("primeiro_token_s", "total_s", "carga_s", "prompt_s", "tokens_prompt", "historico_tokens"):
            self.assertIn(key, resp)

    def test_preparo_distinguishes_opening_from_resume(self):
        s, c = make(self.tmp.name)
        s.warm_up(now=T0)
        "".join(s.reply("oi", now=T0))
        s.warm_up(now=T0)
        sits = [r["situacao"] for r in self.rows(s) if r["tipo"] == "preparo"]
        self.assertEqual(sits, ["abertura", "retomada"])

    def test_disabled_writes_nothing(self):
        s, c = make(self.tmp.name, traces_enabled=False)
        s.warm_up(now=T0)
        "".join(s.reply("oi", now=T0))
        self.assertFalse(Path(s.traces.path).exists())

    def test_write_failure_never_breaks_conversation(self):
        s, c = make(self.tmp.name)
        s.traces.path = Path(self.tmp.name)  # é uma pasta: abrir para gravar falha
        c.script = ["ok"]
        self.assertEqual("".join(s.reply("oi", now=T0)), "ok")
        self.assertTrue(s.traces.last_error)


class SummaryFailureTests(unittest.TestCase):
    """v0.4.1: resumo que falha não pode apagar contexto enquanto couber na janela."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def session(self, **kw):
        s, c = make(self.tmp.name, **kw)
        s.memory.max_tokens = 800
        c.script = ["resposta " + "y" * 300] * 80
        return s, c

    def fill(self, s):
        i = 0
        while not s.maintenance_due():
            list(s.reply(f"mensagem {i} " + "x" * 300, now=T0))
            i += 1

    def test_empty_summary_counts_as_failure(self):
        s, c = self.session()
        self.fill(s)
        c.summary = "   "
        rep = s.maintain(rewarm=False)
        self.assertTrue(rep.kept)
        self.assertEqual(rep.dropped, 0)

    def test_retries_after_history_grows(self):
        s, c = self.session()
        self.fill(s)
        c.fail_internal = True
        s.maintain(rewarm=False)
        self.assertFalse(s.maintenance_due())
        c.fail_internal = False
        while not s.maintenance_due():
            list(s.reply("mais " + "x" * 300, now=T0))
        rep = s.maintain(rewarm=False)
        self.assertTrue(rep.summarized)
        self.assertGreater(rep.dropped, 0)

    def test_at_hard_limit_drops_with_code_summary(self):
        s, c = self.session(num_ctx=2048, num_predict=256, memory_max_tokens=1200)
        s.memory.max_tokens = 800
        for i in range(12):  # passa do teto físico sem deixar o reply() cortar
            s.memory.add_exchange(f"Moro em Recife {i} " + "x" * 300, "ok " + "y" * 300, auto_trim=False)
        self.assertGreater(s.memory.tokens(), s.hard_budget())
        c.fail_internal = True
        rep = s.maintain(rewarm=False)
        self.assertGreater(rep.dropped, 0)
        self.assertTrue(rep.fallback)
        self.assertFalse(rep.summarized)
        self.assertIn("Disse: Moro em Recife", s.memory.summary)


class IdleWorkTests(unittest.TestCase):
    """v0.4.1: manutenção e extração fora do caminho da resposta."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def session(self, **kw):
        s, c = make(self.tmp.name, base_memory_enabled=True, **kw)
        s.memory.max_tokens = 800
        c.script = ["resposta " + "y" * 300] * 80
        c.extraction = {"fatos": [{"categoria": "identidade", "fato": "O usuário mora em Recife.",
                                    "trecho_fonte": "Moro em Recife"}]}
        return s, c

    def fill_due(self, s):
        list(s.reply("Moro em Recife.", now=T0))
        i = 0
        while not s.maintenance_due():
            list(s.reply(f"mensagem {i} " + "x" * 300, now=T0))
            i += 1

    def extraction_calls(self, c):
        from maddie.engine import EXTRACT_SYSTEM
        return sum(1 for call in c.calls if call["messages"][0]["content"] == EXTRACT_SYSTEM)

    def test_due_is_not_urgent_far_from_hard_limit(self):
        s, c = self.session()
        self.fill_due(s)
        self.assertTrue(s.maintenance_due())
        self.assertFalse(s.maintenance_urgent())  # janela de 16k: espera o ócio
        self.assertTrue(s.has_idle_work())

    def test_urgent_maintenance_defers_extraction(self):
        s, c = self.session()
        self.fill_due(s)
        rep = s.maintain(rewarm=False, extract=False)
        self.assertGreater(rep.dropped, 0)
        self.assertEqual(self.extraction_calls(c), 0)
        self.assertIn("Moro em Recife.", s.pending_fact_texts)
        self.assertTrue(s.has_idle_work())
        rep2 = s.idle_work()
        self.assertEqual(self.extraction_calls(c), 1)
        self.assertEqual(s.pending_fact_texts, [])
        self.assertEqual([f["fato"] for f, _ in rep2.facts], ["O usuário mora em Recife."])
        self.assertIn("continua", c.calls[-1]["messages"][-1]["content"])  # reaqueceu a conversa

    def test_failed_idle_extraction_keeps_texts_and_backs_off(self):
        s, c = self.session()
        self.fill_due(s)
        s.maintain(rewarm=False, extract=False)
        c.fail_internal = True
        rep = s.idle_work()
        self.assertIn("extração de fatos falhou", rep.error)
        self.assertIn("Moro em Recife.", s.pending_fact_texts)
        self.assertFalse(s.has_idle_work())  # espera PENDING_RETRY_S

    def test_idle_maintenance_extracts_inline(self):
        s, c = self.session()
        self.fill_due(s)
        rep = s.idle_work()
        self.assertGreater(rep.dropped, 0)
        self.assertEqual(self.extraction_calls(c), 1)


class ShortResumeTests(unittest.TestCase):
    """v0.4.1: reabrir relê só resumo + recentes, sem perder nada da conversa salva."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def long_state(self, n=30):
        s, c = make(self.tmp.name)
        for i in range(n):
            s.memory.add_exchange(f"fala {i} " + ("Moro em Natal. " if i == 0 else "") + "x" * 300,
                                  "resp " + "y" * 300, auto_trim=False)
        return s.export_state()

    def test_reopen_keeps_only_recent_in_prompt_and_nothing_is_lost(self):
        state = self.long_state()
        s, c = make(self.tmp.name, resume_max_tokens=1500)
        s.load_state(state)
        self.assertLessEqual(s.memory.tokens(), 1500)
        self.assertGreater(len(s.memory.deferred), 0)
        self.assertEqual(len(s.memory) + len(s.memory.deferred), 30)
        self.assertEqual(s.memory.exchanges()[-1][0], state["contexto"][-1]["user"])  # o recente ficou
        prompt = json.dumps(s.memory.build_messages(s.system_prompt, "oi"), ensure_ascii=False)
        self.assertNotIn("fala 0 ", prompt)  # o antigo não vai ao modelo...
        saved = s.export_state()
        self.assertEqual(len(saved["contexto"]) + len(saved["adiadas"]), 30)  # ...mas continua salvo
        s2, _ = make(self.tmp.name, resume_max_tokens=1500)
        s2.load_state(saved)  # reabrir de novo não perde as adiadas
        self.assertEqual(len(s2.memory) + len(s2.memory.deferred), 30)

    def test_short_conversation_is_untouched(self):
        state = self.long_state(3)
        s, c = make(self.tmp.name)
        s.load_state(state)
        self.assertEqual((len(s.memory), s.memory.deferred), (3, []))

    def test_idle_summarizes_deferred_with_old_facts(self):
        s, c = make(self.tmp.name, resume_max_tokens=1500)
        s.load_state(self.long_state())
        self.assertTrue(s.has_idle_work())
        c.summary = "Fatos do usuário:" + chr(10) + "- mora em Natal" + chr(10) + "Assuntos:" + chr(10) + "- conversa"
        rep = s.idle_work()
        self.assertTrue(rep.summarized)
        self.assertEqual(s.memory.deferred, [])
        self.assertIn("mora em Natal", s.memory.summary)
        from maddie.engine import SUMMARY_SYSTEM
        req = next(call for call in c.calls if call["messages"][0]["content"] == SUMMARY_SYSTEM)
        self.assertIn("fala 0 Moro em Natal", req["messages"][1]["content"])  # o resumo leu as adiadas
        self.assertFalse(s.has_idle_work())

    def test_failed_deferred_summary_keeps_them(self):
        s, c = make(self.tmp.name, resume_max_tokens=1500)
        s.load_state(self.long_state())
        n = len(s.memory.deferred)
        c.fail_internal = True
        rep = s.idle_work()
        self.assertTrue(rep.kept)
        self.assertEqual(len(s.memory.deferred), n)
        self.assertEqual(len(s.export_state()["adiadas"]), n)
        self.assertFalse(s.has_idle_work())  # espera antes de tentar de novo

    def test_idle_compaction_shrinks_live_history(self):
        s, c = make(self.tmp.name, resume_max_tokens=1500)
        for i in range(20):
            s.memory.add_exchange(f"fala {i} " + "x" * 300, "resp " + "y" * 300, auto_trim=False)
        self.assertFalse(s.has_idle_work())          # abaixo do orçamento normal: nada a fazer...
        self.assertTrue(s.has_idle_work(compact=True))  # ...mas depois de muito tempo parado, compacta
        rep = s.idle_work(compact=True)
        self.assertTrue(rep.summarized)
        self.assertLessEqual(s.memory.tokens(), 1500)
        self.assertEqual(s.memory.deferred, [])

    def test_compaction_disabled(self):
        s, c = make(self.tmp.name, resume_max_tokens=1500, idle_compact_s=0)
        for i in range(20):
            s.memory.add_exchange(f"fala {i} " + "x" * 300, "resp " + "y" * 300, auto_trim=False)
        self.assertFalse(s.has_idle_work(compact=True))


if __name__ == "__main__":
    unittest.main()
