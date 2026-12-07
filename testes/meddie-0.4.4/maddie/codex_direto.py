"""Inicia o Codex autenticado e verifica o parecer entregue pelo MCP."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def executar(store, task_id):
    store.read_for("codex", task_id)
    if any(row["agent"] == "codex" for row in store.local_details(task_id)[1]):
        raise ValueError("O Codex já entregou o parecer.")
    cli = shutil.which("codex.exe") or shutil.which("codex")
    if not cli:
        raise RuntimeError("Instale o Codex CLI e execute codex login.")
    python = Path(sys.executable).with_name("python.exe") if os.name == "nt" else Path(sys.executable)
    server = Path(__file__).resolve().parents[1] / "mcp_meddie.py"
    args = ["-B", str(server), "--cliente", "codex", "--tarefa", task_id, "--banco", str(store.path.resolve())]
    cmd = [cli, "-a", "never", "-c", "forced_login_method=\"chatgpt\"", "-c",
           "mcp_servers.meddie_tarefa.command=" + json.dumps(str(python), ensure_ascii=False),
           "-c", "mcp_servers.meddie_tarefa.args=" + json.dumps(args, ensure_ascii=False),
           "exec", "--ephemeral", "--skip-git-repo-check", "-s", "read-only", "-"]
    prompt = (f"Use apenas o MCP meddie_tarefa. Leia ler_contexto_aprovado para o ID {task_id}. "
              "Responda ao pedido como parecer em texto, usando o contexto como referência. "
              "Registre o parecer com registrar_resultado no mesmo ID, até 12000 caracteres.")
    env = {k: v for k, v in os.environ.items() if k.upper() not in {"OPENAI_API_KEY", "CODEX_API_KEY"}}
    with tempfile.TemporaryDirectory() as cwd:
        result = subprocess.run(cmd, input=prompt.encode(), cwd=cwd, env=env, timeout=300,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if not any(row["agent"] == "codex" for row in store.local_details(task_id)[1]):
        raise RuntimeError(f"Codex encerrou sem registrar parecer (código {result.returncode}). "
                           "Confira codex login status, conexão, acesso ao MCP e limite do plano.")
