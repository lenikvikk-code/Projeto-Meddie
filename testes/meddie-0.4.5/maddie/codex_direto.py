"""Execução de uma tarefa MCP aprovada, independente da janela de pareceres."""

from __future__ import annotations

from functools import partial
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

from .capabilities import Capability, TaskState
from .central import CentralStore

TIMEOUT = 300
ERRORS = {
    "indisponivel": "Codex CLI indisponível. Confira a instalação e o PATH.",
    "login": "Autenticação necessária. Entre com sua conta do ChatGPT em codex login.",
    "limite": "Limite de uso do plano atingido. Tente depois da renovação.",
    "rede": "Conexão indisponível. Verifique a rede e tente mais tarde.",
    "prazo": "Prazo da execução esgotado. Consulte o último estado antes de tentar novamente.",
    "mcp": "Falha ao iniciar a integração MCP. Confira o Python e requirements-mcp.txt.",
    "sem_parecer": "O Codex encerrou sem registrar o parecer. Confira a conexão e o login.",
    "interno": "Falha ao executar a tarefa. Verifique o acesso ao banco local e ao Codex.",
}


def _cli():
    return shutil.which("codex.exe") or shutil.which("codex")


def _diagnostic(error: bytes) -> str:
    """Somente códigos conhecidos poderão ser persistidos ou mostrados ao usuário."""
    text = error.lower()
    for code, patterns in (
        ("limite", (b"usage limit", b"rate limit", b"429", b"quota exceeded", b"usage_limit")),
        ("login", (b"not logged in", b"unauthorized", b"401", b"login required",
                   b"please log in", b"authentication failed", b"token expired", b"invalid_grant")),
        ("rede", (b"connection refused", b"dns error", b"network unreachable", b"error sending request")),
        ("mcp", (b"no module named", b"mcp startup failed", b"failed to initialize mcp", b"mcp client for")),
    ):
        if any(pattern in text for pattern in patterns):
            return code
    return "sem_parecer"


def _command(cli: str, store: CentralStore, task_id: str, run_id: str) -> list[str]:
    python = Path(sys.executable)
    if os.name == "nt" and python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    server = Path(__file__).resolve().parents[1] / "mcp_meddie.py"
    args = ["-B", str(server), "--cliente", "codex", "--tarefa", task_id,
            "--execucao", run_id, "--banco", str(store.path.resolve())]
    return [
        cli, "-a", "never", "-c", 'forced_login_method="chatgpt"',
        "-c", "mcp_servers.meddie_tarefa.command=" + json.dumps(str(python), ensure_ascii=False),
        "-c", "mcp_servers.meddie_tarefa.args=" + json.dumps(args, ensure_ascii=False),
        "exec", "--ephemeral", "--skip-git-repo-check", "-s", "read-only", "-",
    ]


def _stop(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"], timeout=3,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        else:
            os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        if process.poll() is None:
            process.kill()
            process.wait(timeout=2)


def _execute_process(store, task_id, run_id, shutdown, timeout_s):
    cli = _cli()
    if not cli:
        return "indisponivel"
    if shutdown.is_set():
        store.end_run(task_id, run_id, TaskState.CANCELLED)
        return ""
    if not store.start(task_id, run_id):
        return ""
    prompt = (f"Use apenas o MCP meddie_tarefa. Leia ler_contexto_aprovado para o ID {task_id}. "
              "Responda ao pedido como parecer em texto, usando o contexto como referência. "
              "Registre o parecer com registrar_resultado no mesmo ID, até 12000 caracteres.")
    env = {k: v for k, v in os.environ.items() if k.upper() not in {"OPENAI_API_KEY", "CODEX_API_KEY"}}
    deadline = time.monotonic() + timeout_s
    with tempfile.TemporaryDirectory() as cwd:
        cmd = _command(cli, store, task_id, run_id)
        with subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            cwd=cwd, env=env, start_new_session=os.name != "nt",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as process:
            data = prompt.encode()
            try:
                while True:
                    try:
                        _, errors = process.communicate(data, timeout=0.4)
                        return _diagnostic(errors or b"")
                    except subprocess.TimeoutExpired:
                        data = None
                    if shutdown.is_set():
                        store.end_run(task_id, run_id, TaskState.CANCELLED)
                        return ""
                    if time.monotonic() >= deadline:
                        return "prazo"
                    current = store.run_details(task_id)
                    if (not current or current["run_id"] != run_id
                            or current["state"] not in (TaskState.RUNNING.value, TaskState.COMPLETED.value)):
                        return ""
            finally:
                _stop(process)


def executar(store: CentralStore, task_id: str, shutdown=None, *, timeout_s: int = TIMEOUT):
    """Uma entrega transacional do MCP prevalece até sobre uma falha posterior do CLI."""
    run_id = store.reserve(task_id, timeout_s)
    try:
        code = _execute_process(store, task_id, run_id, shutdown or threading.Event(), timeout_s)
    except FileNotFoundError:
        code = "indisponivel"
    except (OSError, sqlite3.Error, subprocess.SubprocessError):
        code = "interno"
    if code:
        store.end_run(task_id, run_id, TaskState.FAILED, code)
    current = store.run_details(task_id)
    if current and current["run_id"] == run_id and current["state"] == TaskState.FAILED.value:
        raise RuntimeError(ERRORS.get(current["diagnostic"], ERRORS["interno"]))


def codex_capability(store: CentralStore, shutdown: threading.Event) -> Capability[str, None]:
    return Capability(
        identifier="codex", description="Parecer externo por tarefa aprovada",
        permissions=("contexto_aprovado", "serviço_externo"),
        available=lambda: bool(_cli()), execute=partial(executar, store, shutdown=shutdown),
        state=store.codex_state, cancel=store.cancel, timeout_s=TIMEOUT,
    )
