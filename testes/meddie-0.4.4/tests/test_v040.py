"""Testes da 0.4.0: conversas salvas, modo Pensar, energia e configuração nova. Sem Ollama."""

import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from maddie import chats, config, power
from maddie.context import NOTE_PREFIX
from maddie.engine import HIDDEN_MAX_TOKENS, RESUME, THINK_MIN_PREDICT, ChatSession
from maddie.memory import ConversationMemory
from maddie.ollama_client import TEXT_MODEL, OllamaClient, missing_model_hint

BRT = timezone(timedelta(hours=-3), "BRT")
T0 = datetime(2026, 11, 21, 10, 0, tzinfo=BRT)


class Fake:
    """Cliente falso que aceita os parâmetros novos (think, on_thinking)."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.calls = []

    def chat_stream(self, messages, cancelled=lambda: False, stats=None, options=None, fmt=None, **kw):
        self.calls.append({"messages": [dict(m) for m in messages], "options": options, **kw})
        if options and options.get("num_predict") == HIDDEN_MAX_TOKENS:
            yield "Pronta." if "Pronta" in messages[-1]["content"] else "Certo."
            return
        if kw.get("on_thinking"):
            kw["on_thinking"](10)
        yield "resposta"

    def chat_once(self, messages, options=None, fmt=None, cancelled=lambda: False, stats=None):
        return "".join(self.chat_stream(messages, cancelled, stats, options, fmt))


def session(tmp):
    cfg = config.Config()
    return ChatSession(cfg, "Você é a Meddie.", tmp, client=Fake(cfg))


class MemoryPersistenceTests(unittest.TestCase):
    def test_roundtrip_keeps_everything_the_model_saw(self):
        m = ConversationMemory()
        m.add_exchange("[Aplicação: x]", "Pronta.", hidden=True, auto_trim=False)
        m.add_exchange("oi", "Olá", "[Aplicação: nota]\noi", raw="Olá 😊", auto_trim=False)
        m.summary, m.dropped = "resumo", 3
        m2 = ConversationMemory()
        m2.load_dicts(json.loads(json.dumps(m.to_dicts())), m.summary, m.dropped)
        self.assertEqual(m2.build_messages("s", "nova"), m.build_messages("s", "nova"))
        self.assertEqual((m2.summary, m2.dropped, len(m2)), ("resumo", 3, 1))

    def test_trailing_hidden_exchanges_are_dropped_on_load(self):
        m = ConversationMemory()
        items = [{"user": "[Aplicação: abertura]", "assistant": "Pronta.", "sent": "[Aplicação: abertura]",
                  "raw": None, "hidden": True},
                 {"user": "oi", "assistant": "Olá", "sent": "oi", "raw": None, "hidden": False},
                 {"user": RESUME, "assistant": "Certo.", "sent": RESUME, "raw": None, "hidden": True}]
        m.load_dicts(items)
        self.assertEqual([d["hidden"] for d in m.to_dicts()], [True, False])

    def test_invalid_history_changes_nothing(self):
        m = ConversationMemory()
        m.add_exchange("a", "b", auto_trim=False)
        for bad in ([{"user": 1, "assistant": "b", "sent": "a"}], "texto", [None]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                m.load_dicts(bad)
        self.assertEqual(m.exchanges(), [("a", "b")])


class SessionStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_reopened_conversation_continues_byte_for_byte(self):
        s = session(self.tmp.name)
        s.warm_up(now=T0)
        list(s.reply("meu nome é Rafael", now=T0))
        state = json.loads(json.dumps(s.export_state()))
        before = s.memory.build_messages(s.system_prompt, "X")

        s2 = session(self.tmp.name)
        s2.load_state(state)
        self.assertEqual(s2.memory.build_messages(s2.system_prompt, "X"), before)
        s2.warm_up(now=T0)                      # retomada: aquece o histórico inteiro
        self.assertEqual(s2.client.calls[-1]["messages"][-1]["content"], RESUME)
        list(s2.reply("como eu me chamo?", now=T0 + timedelta(minutes=1)))
        sent = s2.client.calls[-1]["messages"][-1]["content"]
        self.assertTrue(sent.startswith(NOTE_PREFIX))  # tempo passou: a nova mensagem leva a hora
        self.assertEqual(s2.client.calls[-1]["messages"][:len(before) - 1], before[:-1])

    def test_load_rejects_garbage_without_changing_state(self):
        s = session(self.tmp.name)
        list(s.reply("oi", now=T0))
        with self.assertRaises(ValueError):
            s.load_state({"contexto": [{"user": "x"}]})
        self.assertEqual(s.memory.exchanges(), [("oi", "resposta")])

    def test_think_is_per_message_and_has_room_to_answer(self):
        s = session(self.tmp.name)
        seen = []
        list(s.reply("quanto é 17*23?", now=T0, think=True, on_thinking=seen.append))
        call = s.client.calls[-1]
        self.assertTrue(call["think"])
        self.assertGreaterEqual(call["options"]["num_predict"], THINK_MIN_PREDICT)
        self.assertEqual(seen, [10])
        list(s.reply("obrigado", now=T0))
        self.assertNotIn("think", s.client.calls[-1])  # mensagem comum: requisição como antes


class ChatFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = chats.ChatStore(self.root / "conversas")

    def doc(self, title="T", updated=None):
        d = chats.make_document(title, chats.now_iso(), "m", {"resumo": "", "esquecidas": 0, "contexto": []},
                                [{"role": "user", "text": "oi", "time": "10:00"},
                                 {"role": "maddie", "text": "olá", "time": "10:00"}])
        if updated:
            d["atualizada_em"] = updated
        return d

    def test_write_read_roundtrip_and_no_temp_left(self):
        p = self.store.new_path()
        chats.write_document(p, self.doc())
        self.assertEqual(chats.read_document(p)["mensagens"][1]["text"], "olá")
        self.assertEqual([x.name for x in p.parent.iterdir()], [p.name])

    def test_rejects_foreign_or_newer_files(self):
        p = self.root / "x.json"
        for data in ({"a": 1}, dict(self.doc(), versao=99), dict(self.doc(), mensagens=[{"role": "hacker"}])):
            p.write_text(json.dumps(data), encoding="utf-8")
            with self.subTest(data=str(data)[:40]), self.assertRaises(chats.ChatFileError):
                chats.read_document(p)
        p.write_text("{quebrado", encoding="utf-8")
        with self.assertRaises(chats.ChatFileError):
            chats.read_document(p)

    def test_list_sorted_with_linked_external_files(self):
        a, b = self.store.new_path(), self.store.folder / "outra.json"
        chats.write_document(a, self.doc("antiga", "2026-11-20T10:00:00"))
        chats.write_document(b, self.doc("nova", "2026-11-21T10:00:00"))
        ext = self.root / "fora" / "minha.json"
        chats.write_document(ext, self.doc("de fora", "2026-11-21T11:00:00"))
        self.store.link(ext)
        self.store.link(ext)  # repetir não duplica
        (self.store.folder / "lixo.json").write_text("nada", encoding="utf-8")  # ignorado
        entries = self.store.list()
        self.assertEqual([e.title for e in entries], ["de fora", "nova", "antiga"])
        self.assertEqual([e.external for e in entries], [True, False, False])
        self.assertEqual(entries[0].messages, 2)

    def test_delete_internal_removes_file_but_external_only_unlinks(self):
        a = self.store.new_path()
        chats.write_document(a, self.doc())
        ext = self.root / "fora.json"
        chats.write_document(ext, self.doc())
        self.store.link(ext)
        self.store.delete(a)
        self.store.delete(ext)
        self.assertFalse(a.exists())
        self.assertTrue(ext.exists())        # o arquivo original do usuário nunca é apagado
        self.assertEqual(self.store.list(), [])

    def test_new_path_never_overwrites(self):
        p = self.store.new_path()
        chats.write_document(p, self.doc())
        self.assertNotEqual(self.store.new_path(), p)

    def test_import_markdown_from_v03_export(self):
        md = self.root / "c.md"
        md.write_text("# Conversa com a Maddie — 14/11/2026 16:29\n\nModelo: `qwen3.5:4b`\n\n"
                      "**Você** (16:09)\n\nBom dia!\nTudo bem?\n\n**Maddie** (16:09)\n\nTudo ótimo.\n\n"
                      "**Você** (16:10)\n\nE agora?\n", encoding="utf-8")
        messages, state, title = chats.import_markdown(md)
        self.assertEqual([m["role"] for m in messages], ["user", "maddie", "user"])
        self.assertEqual(messages[0]["text"], "Bom dia!\nTudo bem?")
        self.assertEqual(messages[0]["date"], "2026-11-14")
        self.assertEqual(len(state["contexto"]), 1)  # a última pergunta sem resposta fica só na tela
        self.assertEqual(title, "Bom dia! Tudo bem?")
        m = ConversationMemory()
        m.load_dicts(state["contexto"])
        self.assertEqual(m.exchanges(), [("Bom dia!\nTudo bem?", "Tudo ótimo.")])

    def test_import_markdown_rejects_other_files(self):
        md = self.root / "x.md"
        md.write_text("# Qualquer coisa\n\ntexto", encoding="utf-8")
        with self.assertRaises(chats.ChatFileError):
            chats.import_markdown(md)


class ConfigV040Tests(unittest.TestCase):
    def test_chats_section_roundtrip_and_defaults(self):
        cfg = config.from_dict({})
        self.assertEqual((cfg.chats_save, cfg.chats_dir), (True, "conversas"))
        cfg2 = config.from_dict({"chats": {"save": False, "dir": "minhas"}})
        self.assertEqual(config.from_dict(config.to_dict(cfg2)), cfg2)

    def test_chats_dir_must_stay_inside_the_app(self):
        for bad in ("C:/fora", "../fora", ""):
            with self.subTest(bad=bad), self.assertRaises(config.ConfigError):
                config.from_dict({"chats": {"dir": bad}})


class ThinkingServer(BaseHTTPRequestHandler):
    last = None

    def log_message(self, *a):
        pass

    def do_POST(self):
        type(self).last = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        lines = [{"message": {"role": "assistant", "content": "", "thinking": "17*23 = "}, "done": False},
                 {"message": {"role": "assistant", "content": "", "thinking": "391"}, "done": False},
                 {"message": {"role": "assistant", "content": "É 391."}, "done": False},
                 {"message": {"role": "assistant", "content": ""}, "done": True, "eval_count": 5}]
        for ln in lines:
            self.wfile.write((json.dumps(ln) + "\n").encode())
        self.wfile.flush()


class ClientThinkTests(unittest.TestCase):
    def test_thinking_is_counted_but_not_returned(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), ThinkingServer)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        client = OllamaClient(config.from_dict({"ollama": {"port": srv.server_address[1]}}))
        seen = []
        text = "".join(client.chat_stream([{"role": "user", "content": "x"}], think=True,
                                          on_thinking=seen.append))
        self.assertEqual(text, "É 391.")
        self.assertEqual(seen, [8, 11])
        self.assertIs(ThinkingServer.last["think"], True)
        list(client.chat_stream([{"role": "user", "content": "x"}]))
        self.assertIs(ThinkingServer.last["think"], False)   # sem override: vale o config

    def test_text_model_hint_points_to_the_script(self):
        with mock.patch("maddie.ollama_client.sys.platform", "win32"):
            self.assertIn("criar_modelo_texto.bat", missing_model_hint(TEXT_MODEL))
        with mock.patch("maddie.ollama_client.sys.platform", "linux"):
            self.assertIn("criar_modelo_texto_linux.sh", missing_model_hint(TEXT_MODEL))
        self.assertIn("ollama pull qwen3.5:4b", missing_model_hint("qwen3.5:4b"))

class PowerTests(unittest.TestCase):
    def test_tasklist_parsing(self):
        out = '"ollama app.exe","18796","Console","1","4.307.996 K"\n'
        fake = mock.Mock(stdout=out)
        with mock.patch("maddie.power.subprocess.run", return_value=fake), \
                mock.patch("maddie.power.sys.platform", "win32"):
            self.assertEqual(power.process_memory_mb("ollama app.exe"), 4207)
            self.assertIn("4,1 GB", power.tray_warning())
        fake.stdout = 'INFORMAÇÕES: Nenhuma tarefa em execução.\n'
        with mock.patch("maddie.power.subprocess.run", return_value=fake), \
                mock.patch("maddie.power.sys.platform", "win32"):
            self.assertIsNone(power.process_memory_mb("ollama app.exe"))
            self.assertIsNone(power.tray_warning())


if __name__ == "__main__":
    unittest.main()


class SummaryMergeTests(unittest.TestCase):
    def test_facts_are_never_dropped_and_topics_are_replaced(self):
        from maddie.engine import merge_summary
        first = merge_summary("", "Fatos do usuário:\n- Mora em Curitiba.\n- Tem uma gata chamada Mel.\n"
                                  "Assuntos:\n- fotossíntese\n- sono")
        second = merge_summary(first, "Fatos do usuário:\n- nenhum\nAssuntos:\n- números primos")
        self.assertIn("Mora em Curitiba", second)
        self.assertIn("gata chamada Mel", second)
        self.assertIn("números primos", second)
        self.assertNotIn("fotossíntese", second)
        third = merge_summary(second, "**Fatos do usuário:**\n- mora em curitiba\n- Trabalha como professora.\n"
                                      "**Assuntos:**\n- vacinas")
        self.assertEqual(third.lower().count("curitiba"), 1)     # sem repetir
        self.assertIn("professora", third)

    def test_unformatted_output_keeps_previous_summary(self):
        from maddie.engine import merge_summary
        prev = "Fatos do usuário:\n- Mora em Curitiba.\nAssuntos:\n- sono"
        out = merge_summary(prev, "O usuário falou de vacinas.")
        self.assertTrue(out.startswith(prev))
        self.assertIn("vacinas", out)
