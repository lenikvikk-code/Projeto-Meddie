"""Caixa compartilhada entre a janela local e dois adaptadores MCP."""

from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from .capabilities import TaskState

ACTIVE = (TaskState.WAITING.value, TaskState.RUNNING.value)
CLIENTS = ("codex", "claude")
TARGETS = (*CLIENTS, "ambos")
TITLE_LIMIT, QUESTION_LIMIT, CONTEXT_LIMIT, RESULT_LIMIT = 120, 2000, 8000, 12000


def _time() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _text(value: str, label: str, limit: int) -> str:
    value = value.strip()
    if not 1 <= len(value) <= limit:
        raise ValueError(f"{label} precisa ter de 1 a {limit} caracteres.")
    return value


class CentralStore:
    def __init__(self, path: Path):
        self.path = path
        self._initialized = False

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=4)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("PRAGMA foreign_keys = ON")
                if self._initialized:
                    yield db
                    return
                db.execute("""
                    CREATE TABLE IF NOT EXISTS tasks (
                        id TEXT PRIMARY KEY, title TEXT NOT NULL, question TEXT NOT NULL,
                        context TEXT NOT NULL, target TEXT NOT NULL, created TEXT NOT NULL,
                        revoked INTEGER NOT NULL DEFAULT 0
                    )
                """)
                db.execute("""
                    CREATE TABLE IF NOT EXISTS results (
                        task_id TEXT NOT NULL REFERENCES tasks(id), agent TEXT NOT NULL,
                        answer TEXT NOT NULL, created TEXT NOT NULL,
                        PRIMARY KEY (task_id, agent)
                    )
                """)
                db.execute("""
                    CREATE TABLE IF NOT EXISTS codex_runs (
                        task_id TEXT PRIMARY KEY REFERENCES tasks(id), run_id TEXT NOT NULL,
                        state TEXT NOT NULL, started REAL NOT NULL, deadline REAL NOT NULL,
                        finished REAL, diagnostic TEXT NOT NULL DEFAULT ''
                    )
                """)
                self._initialized = True
                yield db
        finally:
            db.close()

    def approve(self, title: str, question: str, context: str, target: str) -> str:
        """Só usado pela interface local após a confirmação do usuário."""
        title = _text(title, "Título", TITLE_LIMIT)
        question = _text(question, "Pedido", QUESTION_LIMIT)
        if len(context.strip()) > CONTEXT_LIMIT:
            raise ValueError(f"O contexto deve ter até {CONTEXT_LIMIT} caracteres.")
        if target not in TARGETS:
            raise ValueError("Destino inválido.")
        task_id = uuid4().hex
        with self._db() as db:
            db.execute(
                "INSERT INTO tasks(id, title, question, context, target, created) VALUES (?, ?, ?, ?, ?, ?)",
                (task_id, title, question, context.strip(), target, _time()),
            )
        return task_id

    def revoke(self, task_id: str) -> None:
        with self._db() as db:
            db.execute("UPDATE tasks SET revoked = 1 WHERE id = ?", (task_id,))
            db.execute("""
                UPDATE codex_runs SET state = ?, finished = COALESCE(finished, ?), diagnostic = ''
                WHERE task_id = ?
            """, (TaskState.REVOKED.value, time.time(), task_id))

    def local_tasks(self) -> list[dict]:
        with self._db() as db:
            rows = db.execute("""
                SELECT t.id, t.title, t.target, t.created, t.revoked, COUNT(r.agent) AS replies
                FROM tasks t LEFT JOIN results r ON r.task_id = t.id
                GROUP BY t.id ORDER BY t.created DESC, t.rowid DESC LIMIT 100
            """)
            return [dict(row) for row in rows]

    def local_details(self, task_id: str) -> tuple[dict | None, list[dict]]:
        with self._db() as db:
            task = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            results = db.execute(
                "SELECT agent, answer, created FROM results WHERE task_id = ? ORDER BY agent", (task_id,),
            )
            return (dict(task) if task else None), [dict(row) for row in results]

    def count_results(self) -> int:
        with self._db() as db:
            return db.execute("SELECT COUNT(*) FROM results").fetchone()[0]

    def list_for(self, agent: str) -> list[dict]:
        self._check_agent(agent)
        with self._db() as db:
            rows = db.execute("""
                SELECT t.id, t.title, t.created, r.task_id IS NOT NULL AS respondida
                FROM tasks t LEFT JOIN results r ON r.task_id = t.id AND r.agent = ?
                WHERE t.revoked = 0 AND t.target IN (?, 'ambos')
                ORDER BY t.created DESC, t.rowid DESC LIMIT 50
            """, (agent, agent))
            return [dict(row) for row in rows]

    @staticmethod
    def _check_agent(agent: str) -> None:
        if agent not in CLIENTS:
            raise ValueError("Cliente MCP inválido.")

    @staticmethod
    def _allowed(db, task_id: str, agent: str):
        task = db.execute("""
            SELECT id, title, question, context FROM tasks
            WHERE id = ? AND revoked = 0 AND target IN (?, 'ambos')
        """, (task_id, agent)).fetchone()
        if task is None:
            raise ValueError("Tarefa indisponível para este cliente.")
        return task

    @staticmethod
    def _validate_run(db, task_id, run_id):
        if run_id is None:
            return
        run = db.execute("SELECT * FROM codex_runs WHERE task_id = ?", (task_id,)).fetchone()
        if (not run or run["run_id"] != run_id or run["deadline"] <= time.time()
                or run["state"] not in (TaskState.RUNNING.value, TaskState.COMPLETED.value)):
            raise ValueError("A execução já terminou ou foi substituída.")

    def read_for(self, agent: str, task_id: str, run_id: str | None = None) -> dict:
        self._check_agent(agent)
        with self._db() as db:
            db.execute("BEGIN")
            self._validate_run(db, task_id, run_id)
            return dict(self._allowed(db, task_id, agent))

    def submit(self, agent: str, task_id: str, result: str, run_id: str | None = None) -> None:
        self._check_agent(agent)
        result = _text(result, "Resultado", RESULT_LIMIT)
        with self._db() as db:
            # A verificação e a gravação concorrem com a revogação na janela local.
            db.execute("BEGIN IMMEDIATE")
            self._allowed(db, task_id, agent)
            self._validate_run(db, task_id, run_id)
            if agent == "codex" and run_id is None:
                run = db.execute("SELECT state, deadline FROM codex_runs WHERE task_id = ?", (task_id,)).fetchone()
                if run and run["state"] in ACTIVE and run["deadline"] > time.time():
                    raise ValueError("Esta tarefa já está reservada pela execução direta.")
            completed = db.execute(
                "INSERT OR IGNORE INTO results(task_id, agent, answer, created) VALUES (?, ?, ?, ?)",
                (task_id, agent, result, _time()),
            ).rowcount
            if completed == 0:
                prior = db.execute(
                    "SELECT answer FROM results WHERE task_id = ? AND agent = ?", (task_id, agent),
                ).fetchone()
                if prior["answer"] != result:
                    raise ValueError("Este agente já entregou um resultado diferente para esta tarefa.")
            if completed and agent == "codex":
                db.execute("""
                    UPDATE codex_runs SET state = ?, finished = ?, diagnostic = '' WHERE task_id = ?
                """, (TaskState.COMPLETED.value, time.time(), task_id))

    def reserve(self, task_id: str, timeout_s: int) -> str:
        """Reserva antes de criar o processo, inclusive entre duas instâncias da janela."""
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            self._allowed(db, task_id, "codex")
            if db.execute("SELECT 1 FROM results WHERE task_id = ? AND agent = 'codex'", (task_id,)).fetchone():
                raise ValueError("O Codex já entregou o parecer.")
            now = time.time()
            run = db.execute("SELECT state, deadline FROM codex_runs WHERE task_id = ?", (task_id,)).fetchone()
            if run and run["state"] in ACTIVE and run["deadline"] > now:
                raise ValueError("Já existe uma execução em andamento.")
            run_id = uuid4().hex
            db.execute("""
                INSERT OR REPLACE INTO codex_runs (task_id, run_id, state, started, deadline)
                VALUES (?, ?, ?, ?, ?)
            """, (task_id, run_id, TaskState.WAITING.value, now, now + timeout_s))
            return run_id

    def start(self, task_id: str, run_id: str) -> bool:
        with self._db() as db:
            return bool(db.execute("""
                UPDATE codex_runs SET state = ?
                WHERE task_id = ? AND run_id = ? AND state = ? AND deadline > ?
            """, (TaskState.RUNNING.value, task_id, run_id, TaskState.WAITING.value, time.time())).rowcount)

    def end_run(self, task_id: str, run_id: str, state: TaskState, diagnostic: str = "") -> None:
        if state not in (TaskState.CANCELLED, TaskState.FAILED):
            raise ValueError("Transição de execução inválida.")
        with self._db() as db:
            db.execute("""
                UPDATE codex_runs SET state = ?, finished = ?, diagnostic = ?
                WHERE task_id = ? AND run_id = ? AND state IN (?, ?)
            """, (state.value, time.time(), diagnostic, task_id, run_id, *ACTIVE))

    def cancel(self, task_id: str) -> None:
        run = self.run_details(task_id)
        if run:
            self.end_run(task_id, run["run_id"], TaskState.CANCELLED)

    def run_details(self, task_id: str) -> dict | None:
        """Retoma a leitura após reabrir. Expiração nunca provoca reenvio."""
        with self._db() as db:
            run = db.execute("SELECT * FROM codex_runs WHERE task_id = ?", (task_id,)).fetchone()
            if run is None:
                return None
            now = time.time()
            if run["state"] in ACTIVE and now >= run["deadline"]:
                db.execute("""
                    UPDATE codex_runs SET state = ?, finished = deadline, diagnostic = 'prazo'
                    WHERE task_id = ? AND run_id = ? AND state IN (?, ?)
                """, (TaskState.FAILED.value, task_id, run["run_id"], *ACTIVE))
                run = db.execute("SELECT * FROM codex_runs WHERE task_id = ?", (task_id,)).fetchone()
            duration = max(0.0, (run["finished"] or now) - run["started"])
            return dict(run) | {"duration": duration}

    def codex_state(self, task_id: str) -> TaskState:
        task, replies = self.local_details(task_id)
        if task is None:
            return TaskState.DRAFT
        if task["revoked"]:
            return TaskState.REVOKED
        if any(reply["agent"] == "codex" for reply in replies):
            return TaskState.COMPLETED
        run = self.run_details(task_id)
        return TaskState(run["state"]) if run else TaskState.APPROVED
