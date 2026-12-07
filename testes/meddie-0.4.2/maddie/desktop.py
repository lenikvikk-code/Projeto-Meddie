"""Detecção de arquivos e leitura limitada para o protótipo desktop."""

from __future__ import annotations

import json
import stat
from dataclasses import dataclass
from pathlib import Path

FORMATS = {".txt", ".md", ".pdf"}
TEXT_BYTES = 128 * 1024
PDF_BYTES = 4 * 1024 * 1024
MAX_CHARS = 3000
PDF_PAGES = 3


@dataclass(frozen=True)
class Document:
    folder: Path
    name: str
    stamp: tuple[int, int]

    @property
    def path(self) -> Path:
        return self.folder / self.name


def fingerprint(path: Path) -> tuple[int, int] | None:
    attrs = path.lstat()
    if (not stat.S_ISREG(attrs.st_mode)
            or getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        return None
    return attrs.st_size, attrs.st_mtime_ns


class FolderWatch:
    """Observa só o primeiro nível. Um arquivo novo precisa estabilizar por duas leituras."""

    def __init__(self, folder: Path):
        self.folder = folder.resolve(strict=True)
        if not self.folder.is_dir():
            raise NotADirectoryError(self.folder)
        self._known = self._snapshot()
        self._waiting: dict[str, tuple[int, int]] = {}

    def _snapshot(self) -> dict[str, tuple[int, int]]:
        if self.folder.resolve(strict=True) != self.folder:
            raise OSError("A pasta monitorada mudou de endereço.")
        files = {}
        for path in self.folder.iterdir():
            if path.name.startswith((".", "~")) or path.suffix.lower() not in FORMATS:
                continue
            try:
                stamp = fingerprint(path)
            except OSError:
                continue
            if stamp is not None:
                files[path.name] = stamp
        return files

    def scan(self) -> list[Document]:
        now = self._snapshot()
        self._known = {name: stamp for name, stamp in self._known.items() if name in now}
        waiting = {name: stamp for name, stamp in now.items() if name not in self._known}
        ready = [
            Document(self.folder, name, stamp)
            for name, stamp in waiting.items() if self._waiting.get(name) == stamp
        ]
        for doc in ready:
            self._known[doc.name] = doc.stamp
            del waiting[doc.name]
        self._waiting = waiting
        return sorted(ready, key=lambda item: item.stamp[1])


def checked_path(doc: Document) -> Path:
    path = doc.path
    if (path.parent != doc.folder or path.suffix.lower() not in FORMATS
            or path.resolve(strict=True) != path or fingerprint(path) != doc.stamp):
        raise ValueError("O arquivo mudou, saiu da pasta ou é um atalho.")
    return path


def _text_excerpt(path: Path) -> tuple[list[str], bool]:
    with path.open("rb") as handle:
        raw = handle.read(TEXT_BYTES + 1)
    clipped = len(raw) > TEXT_BYTES
    raw = raw[:TEXT_BYTES]
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    lines = [f"Linha {n}: {line.strip()}" for n, line in enumerate(text.splitlines(), 1) if line.strip()]
    return lines, clipped


def _pdf_excerpt(path: Path) -> tuple[list[str], bool]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ValueError("Para ler PDF textual, instale pypdf ou use TXT/Markdown.") from exc
    with path.open("rb") as handle:
        try:
            reader = PdfReader(handle)
            if reader.is_encrypted:
                raise ValueError("PDF protegido por senha.")
            pages = len(reader.pages)
            return [
                f"Página {index + 1}: {text}"
                for index in range(min(PDF_PAGES, pages))
                if (text := (reader.pages[index].extract_text() or "").strip())
            ], pages > PDF_PAGES
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("Não consegui extrair texto deste PDF.") from exc


def read_document(doc: Document) -> str:
    """Chamado apenas após a confirmação. O texto bruto é usado em uma requisição."""
    path = checked_path(doc)
    pdf = path.suffix.lower() == ".pdf"
    if pdf and doc.stamp[0] > PDF_BYTES:
        raise ValueError("O protótipo lê PDFs de até 4 MB. Use um PDF menor ou um TXT.")
    sections, clipped = _pdf_excerpt(path) if pdf else _text_excerpt(path)
    checked_path(doc)
    text = "\n".join(sections)
    if not text:
        raise ValueError("Nenhum texto encontrado. PDF digitalizado exige OCR.")
    return json.dumps({
        "arquivo": path.name,
        "recorte": clipped or len(text) > MAX_CHARS,
        "trechos": text[:MAX_CHARS],
    }, ensure_ascii=False)
