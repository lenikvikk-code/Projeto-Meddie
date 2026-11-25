"""Leitura de arquivos locais para conversar sobre eles (v0.3.5).

Inspirado nas ferramentas `file_read`, `pdf_tool` e `scan_chunks` do OpenJarvis
(Apache-2.0), reescrito para a Maddie:
- o arquivo é só LIDO; nada é copiado nem gravado em disco, o texto fica em RAM;
- o texto é cortado em trechos e indexado (BM25); só os trechos que têm a ver com
  a pergunta vão ao modelo, porque a janela de contexto é pequena;
- .txt, .md, .csv, .json, .log e .docx usam só a biblioteca padrão. PDF precisa
  do pacote opcional `pypdf` (pip install pypdf).
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree

from .retrieval import BM25Index

TEXT_EXTENSIONS = (".txt", ".md", ".csv", ".tsv", ".json", ".log", ".ini", ".xml", ".html", ".py", ".bat", ".sql")
SUPPORTED = TEXT_EXTENSIONS + (".pdf", ".docx")
MAX_FILE_BYTES = 25 * 2**20     # acima disso, recusa (leitura e indexação travariam a janela)
MAX_TEXT_CHARS = 600_000        # texto além disso é ignorado (e o usuário é avisado)
MIN_CHUNK_CHARS = 200

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class DocumentError(Exception):
    """Erro com mensagem já legível para o usuário."""


@dataclass
class Document:
    name: str
    path: str
    chunks: list[str]
    chars: int
    truncated: bool = False
    index: BM25Index = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.index = BM25Index(self.chunks)

    def marker(self, i: int) -> str:
        """Etiqueta de um trecho. É por ela que o motor sabe se o trecho já está na conversa."""
        return f'trecho {i + 1} de {len(self.chunks)} do arquivo "{self.name}"'

    def describe(self) -> str:
        n = len(self.chunks)
        extra = " (arquivo grande: só o começo foi lido)" if self.truncated else ""
        return f"{self.name}: {self.chars:,} caracteres em {n} {'trecho' if n == 1 else 'trechos'}{extra}".replace(",", ".")


# ---------- leitura ----------
def _read_text(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def _read_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader  # dependência opcional
    except ImportError as exc:
        raise DocumentError("Para ler PDF é preciso instalar o pacote pypdf: rode 'pip install pypdf' "
                            "no terminal e abra a Maddie de novo.") from exc
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            raise DocumentError("O PDF está protegido por senha.")
        parts, total = [], 0
        for page in reader.pages:
            text = page.extract_text() or ""
            parts.append(text)
            total += len(text)
            if total > MAX_TEXT_CHARS:
                break
    except DocumentError:
        raise
    except Exception as exc:  # o pypdf levanta tipos variados em PDF corrompido
        raise DocumentError(f"Não consegui ler o PDF: {exc}") from exc
    text = "\n\n".join(parts)
    if not text.strip():
        raise DocumentError("O PDF não tem texto (parece digitalizado como imagem). A Maddie não faz OCR.")
    return text


def _read_docx(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as z:
            root = ElementTree.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, OSError) as exc:
        raise DocumentError(f"Não consegui ler o .docx: {exc}") from exc
    paragraphs = []
    for p in root.iter(_W + "p"):
        text = "".join(t.text or "" for t in p.iter(_W + "t"))
        if text.strip():
            paragraphs.append(text)
    return "\n\n".join(paragraphs)


# ---------- corte em trechos ----------
def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _split_long(piece: str, size: int) -> list[str]:
    """Quebra um bloco maior que `size` em frases; se não der, corta no espaço."""
    out, cur = [], ""
    for sent in re.split(r"(?<=[.!?;:])\s+|\n", piece):
        while len(sent) > size:
            cut = sent.rfind(" ", 0, size)
            cut = cut if cut > size // 2 else size
            if cur:
                out.append(cur)
                cur = ""
            out.append(sent[:cut].strip())
            sent = sent[cut:].strip()
        if cur and len(cur) + 1 + len(sent) > size:
            out.append(cur)
            cur = sent
        else:
            cur = f"{cur} {sent}".strip()
    if cur:
        out.append(cur)
    return out


def split_chunks(text: str, size: int = 1000) -> list[str]:
    """Corta o texto em trechos de até `size` caracteres, respeitando parágrafos quando dá."""
    size = max(MIN_CHUNK_CHARS, size)
    chunks, cur = [], ""
    for para in _clean(text).split("\n\n"):
        para = para.strip()
        if not para:
            continue
        pieces = [para] if len(para) <= size else _split_long(para, size)
        for piece in pieces:
            if cur and len(cur) + 2 + len(piece) > size:
                chunks.append(cur)
                cur = piece
            else:
                cur = f"{cur}\n\n{piece}" if cur else piece
    if cur:
        chunks.append(cur)
    return chunks


def load_document(path: str | Path, chunk_chars: int = 1000) -> Document:
    """Lê e indexa um arquivo. Levanta DocumentError com mensagem pronta para a tela."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in SUPPORTED:
        raise DocumentError(f"Tipo de arquivo não suportado: {ext or '(sem extensão)'}. "
                            f"Aceitos: {', '.join(SUPPORTED)}.")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise DocumentError(f"Não consegui abrir o arquivo: {exc}") from exc
    if size > MAX_FILE_BYTES:
        raise DocumentError(f"Arquivo grande demais ({size / 2**20:.0f} MB). O limite é "
                            f"{MAX_FILE_BYTES // 2**20} MB.")
    try:
        if ext == ".pdf":
            text = _read_pdf(path)
        elif ext == ".docx":
            text = _read_docx(path)
        else:
            text = _read_text(path)
    except OSError as exc:
        raise DocumentError(f"Não consegui ler o arquivo: {exc}") from exc
    text = _clean(text)
    if not text:
        raise DocumentError("O arquivo está vazio ou não tem texto legível.")
    truncated = len(text) > MAX_TEXT_CHARS
    if truncated:
        text = text[:MAX_TEXT_CHARS]
    name = path.name.replace('"', "'")
    return Document(name=name, path=str(path), chunks=split_chunks(text, chunk_chars),
                    chars=len(text), truncated=truncated)
