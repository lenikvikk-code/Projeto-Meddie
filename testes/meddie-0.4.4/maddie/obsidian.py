"""Busca FTS5 em memória nas notas de um único projeto do Obsidian."""

from __future__ import annotations

import os
import re
import sqlite3
import stat
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

PROJECT_DIR = Path(os.environ.get(
    "MEDDIE_OBSIDIAN_DIR", str(Path.home() / "Obsidian" / "Lenik" / "Projetos" / "Meddie")
)).expanduser()
MAX_BYTES = 96 * 1024


@dataclass(frozen=True)
class NoteHit:
    note: str
    line: int
    excerpt: str

    def citation(self) -> str:
        return f"Fonte: Projetos/Meddie/{self.note}, linha {self.line}\n{self.excerpt}"


def _chunks(path: Path):
    with path.open("rb") as file:
        text = file.read(MAX_BYTES).decode("utf-8-sig", errors="replace")
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        start = next((i + 1 for i, line in enumerate(lines[1:], 1) if line.strip() == "---"), 0)
    else:
        start = 0
    for i in range(start, len(lines)):
        line = lines[i].strip()
        if line and not line.startswith(("```", "~~~")):
            yield path.name, i + 1, line[:900]


def search_notes(query: str, folder: Path | None = None) -> list[NoteHit]:
    terms = list(dict.fromkeys(re.findall(r"[^\W_]+", query[:250], flags=re.UNICODE)))[:8]
    if not terms:
        return []
    match = " OR ".join(f'"{term}"' for term in terms)
    folder = (folder or PROJECT_DIR).resolve(strict=True)
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("""
            CREATE VIRTUAL TABLE notes USING fts5(note, line UNINDEXED, body, tokenize='unicode61 remove_diacritics 2')
        """)
        for path in sorted(folder.glob("*.md"))[:32]:
            attrs = path.lstat()
            if (not stat.S_ISREG(attrs.st_mode)
                    or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                continue
            db.executemany("INSERT INTO notes(note, line, body) VALUES (?, ?, ?)", _chunks(path))
        rows = db.execute("""
            SELECT note, line, body FROM notes WHERE notes MATCH ?
            ORDER BY bm25(notes, 1.5, 0.0, 1.0), note, line LIMIT 20
        """, (match,))
        return [NoteHit(*row) for row in rows]
