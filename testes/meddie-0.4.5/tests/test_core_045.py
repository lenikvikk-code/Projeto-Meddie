"""Contratos do núcleo sem Tk, Ollama ou modelos."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from maddie import config
from maddie.core import Conversation, budget
from maddie.ollama_client import OllamaError
from maddie.router import route
from tests.test_engine import make


class IntentTests(unittest.TestCase):
    def test_local_clock(self):
        now = datetime(2026, 12, 14, 14, 10)
        self.assertEqual(route("Meddie, que horas são?", now).reply, "14:10")
        self.assertEqual(route("Qual o dia da semana?", now).reply, "Segunda-feira.")
        self.assertIn("14 de dezembro de 2026", route("Que dia é hoje?", now).reply)

    def test_context_matters(self):
        for text in ("Que oração", "Que oração bonita!", "Dá tempo de terminar hoje?", "Ela mandou parar", "1/0", "3 ** 1000",
                     "145 kg para m", "14/12/2026", "2026-12-14", "Diz que horas são e me acalma",
                     "Como ativar modo voz?", "__import__('os')", "12.000 + 1"):
            self.assertIsNone(route(text), text)

    def test_decimal_and_units(self):
        for text, result in (("diga só o resultado de 3 mais 5.", "8"), ("0,1 + 0,2", "0,3"), ("Quanto é 18 vezes 7?", "126"),
                             ("(10 - 2) / 4", "2"), ("2 ha em m²", "20000 m²"),
                             ("1,5 h em min", "90 min"), ("2,5 metros em cm", "250 cm")):
            self.assertEqual(route(text).reply, result)

    def test_commands(self):
        self.assertEqual(route("Ativar modo voz!").action, "voice_on")
        self.assertEqual(route("Pare de falar").action, "stop")

    def test_profile(self):
        cfg = config.replace(config.Config(), answer_profile="natural")
        self.assertEqual(budget(cfg, "olá"), 192)
        self.assertEqual(budget(cfg, "olá", True), 96)
        self.assertEqual(budget(cfg, "explique em detalhes", True), 512)
        self.assertEqual(budget(cfg, "faça uma análise extensa"), 1024)
        self.assertEqual(budget(config.replace(cfg, answer_profile="livre", num_predict=-1), "oi"), -1)


class ConversationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.session, self.client = make(self.tmp.name, answer_profile="natural", traces_enabled=True)
        self.core = Conversation(self.session)

    def test_tool_memory_and_privacy(self):
        a = list(self.core.events("32+17"))
        self.assertEqual([e.kind for e in a], ["chunk", "first_sentence", "done"])
        self.assertEqual(a[0].data, "49")
        self.assertFalse(self.client.calls)
        self.client.script = [["Uma frase.", " Outra."]]
        b = list(self.core.events("referência fictícia", voice=True))
        self.assertEqual(self.client.calls[-1]["options"]["num_predict"], 96)
        self.assertEqual(self.client.calls[-1]["messages"][-2]["content"], "49")
        self.assertNotEqual(a[0].turn.generation_id, b[0].turn.generation_id)
        self.assertEqual(a[0].turn.conversation_id, b[0].turn.conversation_id)
        self.assertNotIn("fictícia", self.session.traces.path.read_text(encoding="utf-8"))

    def test_single_generation(self):
        turn = self.core.reserve()
        with self.assertRaises(RuntimeError):
            self.core.reserve()
        self.core.stop_requested.set()
        self.assertEqual(list(self.core.events("oi", turn=turn))[0].kind, "stopped")
        self.assertEqual(list(self.core.events("parar"))[-1].kind, "command")
        self.assertFalse(self.client.calls)

    def test_unsupported_guess_cannot_replace_fact(self):
        from maddie.memory_store import validate_candidate
        candidate = {"categoria": "identidade", "fato": "O usuário se chama Bruno.",
                     "trecho_fonte": "Meu nome é Breno"}
        self.assertFalse(validate_candidate(candidate, ["Meu nome é Breno"])[0])
        store = self.session.store
        fact, _ = store.add("identidade", "Nome manual.", origem="manual")
        _, reason = store.add("identidade", "Nome diferente.", substitui_id=fact["id"])
        self.assertEqual(reason, "conflito")
        self.assertEqual(store.facts[0]["fato"], "Nome manual.")

    def test_partial_does_not_become_fact(self):
        self.client.script = [["começo", OllamaError("fim inesperado")]]
        final = list(self.core.events("teste"))[-1]
        self.assertEqual(final.kind, "partial")
        self.assertEqual(final.data[0], "começo")
        self.assertFalse(len(self.session.memory))
        self.assertEqual(list(self.core.events("2+3"))[-1].kind, "done")

