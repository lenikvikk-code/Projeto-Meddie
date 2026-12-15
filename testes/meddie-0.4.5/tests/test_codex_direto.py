"""Testes de execução sem chamar cliente autenticado ou consultar conversas reais."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from maddie import codex_direto
from maddie.capabilities import TaskState
from maddie.central import CentralStore


class DirectTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = CentralStore(Path(directory.name) / "central.sqlite3")
        self.task = self.store.approve("Teste", "Responda OK.", "Contexto", "ambos")
        self.quit = threading.Event()
        self.capability = codex_direto.codex_capability(self.store, self.quit)

    def test_only_one_simultaneous_claim(self):
        barrier = threading.Barrier(2)

        def claim():
            store = CentralStore(self.store.path)
            barrier.wait(timeout=5)
            try:
                return store.reserve(self.task, 30)
            except ValueError:
                return None

        with ThreadPoolExecutor(2) as pool:
            first, second = pool.submit(claim), pool.submit(claim)
            self.assertEqual(sum(bool(f.result()) for f in (first, second)), 1)
        self.assertEqual(self.capability.state(self.task), TaskState.WAITING)

    def test_cancel_and_retry_invalidates_old_adapter(self):
        run = self.store.reserve(self.task, 30)
        self.assertTrue(self.store.start(self.task, run))
        self.assertEqual(self.capability.state(self.task), TaskState.RUNNING)
        self.store.submit("claude", self.task, "Resposta Claude")
        self.capability.cancel(self.task)
        self.assertEqual(self.capability.state(self.task), TaskState.CANCELLED)
        with self.assertRaises(ValueError):
            self.store.read_for("codex", self.task, run)
        new = self.store.reserve(self.task, 30)
        self.assertTrue(self.store.start(self.task, new))
        with self.assertRaises(ValueError):
            self.store.submit("codex", self.task, "inválida", run)
        with self.assertRaises(ValueError):
            self.store.submit("codex", self.task, "sem reserva")
        self.store.submit("codex", self.task, "OK", new)
        self.store.submit("codex", self.task, "OK", new)
        self.assertEqual(self.store.count_results(), 2)
        self.assertEqual(self.capability.state(self.task), TaskState.COMPLETED)
        with self.assertRaises(ValueError):
            self.store.reserve(self.task, 30)

    def test_revoke_blocks_started_worker(self):
        run = self.store.reserve(self.task, 30)
        self.store.start(self.task, run)
        self.store.revoke(self.task)
        self.assertEqual(self.capability.state(self.task), TaskState.REVOKED)
        with self.assertRaises(ValueError):
            self.store.submit("codex", self.task, "OK", run)
        with self.assertRaises(ValueError):
            self.store.reserve(self.task, 30)

    def test_lease_expiration_after_crash(self):
        with patch("maddie.central.time.time", return_value=1000.0):
            run = self.store.reserve(self.task, 30)
            self.store.start(self.task, run)
        peer = CentralStore(self.store.path)
        state = peer.run_details(self.task)
        self.assertEqual((state["state"], state["duration"], state["diagnostic"]),
                         ("FALHOU", 30, "prazo"))
        self.assertEqual(peer.count_results(), 0)
        with self.assertRaises(ValueError):
            peer.submit("codex", self.task, "tardio", run)

    def test_sanitized_login_and_quota(self):
        for message, code in [(b"401 Unauthorized", "login"), (b"429 quota exceeded", "limite"),
                              (b"DNS error", "rede"), (b"no module named mcp", "mcp")]:
            self.assertEqual(codex_direto._diagnostic(message + b" secret string"), code)
        with patch("maddie.codex_direto._cli", return_value=None), self.assertRaises(RuntimeError):
            self.capability.execute(self.task)
        self.assertEqual(self.store.run_details(self.task)["diagnostic"], "indisponivel")

    def test_cli_error_does_not_leak(self):
        argv = [sys.executable, "-B", "-c", "import sys;sys.stderr.write('401 Unauthorized secretstring')"]
        with patch.object(codex_direto, "_cli", return_value=sys.executable), \
                patch.object(codex_direto, "_command", return_value=argv), \
                self.assertRaises(RuntimeError) as err:
            self.capability.execute(self.task)
        self.assertNotIn("secretstring", str(err.exception))
        self.assertEqual(self.store.run_details(self.task)["diagnostic"], "login")
        self.assertNotIn(b"secretstring", self.store.path.read_bytes())

    def test_shutdown_signal_stops_subprocess(self):
        argv = [sys.executable, "-B", "-c", "import time;time.sleep(10)"]
        calls = []
        original_popen = subprocess.Popen

        def popen(*args, **kwargs):
            proc = original_popen(*args, **kwargs)
            calls.append(proc)
            self.quit.set()
            return proc

        with patch.object(codex_direto, "_cli", return_value=sys.executable), \
                patch.object(codex_direto, "_command", return_value=argv), \
                patch.object(subprocess, "Popen", side_effect=popen):
            self.capability.execute(self.task)
        self.assertIsNotNone(calls[0].poll())
        self.assertEqual(self.capability.state(self.task), TaskState.CANCELLED)
        self.assertLess(self.store.run_details(self.task)["duration"], 8)
