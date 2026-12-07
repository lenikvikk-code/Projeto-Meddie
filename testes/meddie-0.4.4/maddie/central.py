"""Caixa compartilhada entre a janela local e dois adaptadores MCP."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from uuid import uuid4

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

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=4)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("PRAGMA foreign_keys = ON")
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

    def read_for(self, agent: str, task_id: str) -> dict:
        self._check_agent(agent)
        with self._db() as db:
            return dict(self._allowed(db, task_id, agent))

    def submit(self, agent: str, task_id: str, result: str) -> None:
        self._check_agent(agent)
        result = _text(result, "Resultado", RESULT_LIMIT)
        with self._db() as db:
            # A verificação e a gravação concorrem com a revogação na janela local.
            db.execute("BEGIN IMMEDIATE")
            self._allowed(db, task_id, agent)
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
