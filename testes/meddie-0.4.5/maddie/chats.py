"""Conversas salvas (v0.4): uma conversa por arquivo JSON, gravado a cada mensagem.

O arquivo guarda duas coisas:
- `mensagens`: o que aparece na tela (todas, inclusive as que já saíram da memória
  do modelo), com hora e medições;
- `estado`: o que o modelo precisa para continuar (resumo + histórico com o texto
  exato enviado e a resposta crua; ver ConversationMemory.to_dicts).

Conversas novas ficam na pasta `conversas/`. Um arquivo importado de outra pasta
continua sendo gravado NO ARQUIVO ORIGINAL (decisão do usuário em 21/11/2026); a
lista desses arquivos fica em `conversas/_vinculadas.json`. Um `.md` exportado
pela versão 0.3 é convertido para um arquivo novo em `conversas/` (o `.md`
original não é alterado: gravar JSON nele destruiria a exportação).

Toda gravação é atômica (arquivo temporário + troca): se o app fechar no meio,
fica a versão anterior inteira.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

FORMAT = "meddie-conversa"
VERSION = 1
LINKS_FILE = "_vinculadas.json"
MAX_FILE_BYTES = 50_000_000
TITLE_CHARS = 60
ROLES = ("user", "maddie", "note", "error")


class ChatFileError(Exception):
    """Arquivo de conversa ilegível ou em formato desconhecido."""


@dataclass
class ChatEntry:
    path: Path
    title: str
    updated: str        # ISO, minutos
    messages: int
    external: bool      # arquivo fora da pasta conversas/ (importado e vinculado)


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def make_title(text: str) -> str:
    t = " ".join(text.split())
    return t if len(t) <= TITLE_CHARS else t[:TITLE_CHARS - 1].rstrip() + "…"


def make_document(title: str, created: str, model: str, state: dict, messages: list[dict]) -> dict:
    return {"formato": FORMAT, "versao": VERSION, "titulo": title, "criada_em": created,
            "atualizada_em": now_iso(), "modelo": model, "estado": state, "mensagens": messages}


def validate_document(data) -> dict:
    """Confere a estrutura; devolve o próprio dicionário ou levanta ChatFileError."""
    if not isinstance(data, dict) or data.get("formato") != FORMAT:
        raise ChatFileError("não é um arquivo de conversa da Meddie")
    if not isinstance(data.get("versao"), int) or data["versao"] > VERSION:
        raise ChatFileError("arquivo de conversa de uma versão mais nova da Meddie")
    msgs = data.get("mensagens")
    if not isinstance(msgs, list):
        raise ChatFileError("lista de mensagens ausente")
    for m in msgs:
        if not (isinstance(m, dict) and m.get("role") in ROLES and isinstance(m.get("text"), str)):
            raise ChatFileError("mensagem em formato inválido")
    state = data.get("estado")
    if not isinstance(state, dict) or not isinstance(state.get("contexto", []), list):
        raise ChatFileError("estado da conversa ausente ou inválido")
    if not isinstance(data.get("titulo", ""), str):
        raise ChatFileError("título inválido")
    return data


def read_document(path: str | Path) -> dict:
    path = Path(path)
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ChatFileError("arquivo grande demais (limite 50 MB)")
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise ChatFileError(f"não consegui ler o arquivo: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ChatFileError(f"JSON inválido (linha {exc.lineno})") from exc
    return validate_document(data)


def write_document(path: str | Path, data: dict) -> None:
    """Gravação atômica na mesma pasta do arquivo."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


class ChatStore:
    def __init__(self, folder: str | Path):
        self.folder = Path(folder)

    # ---------- caminhos ----------
    def is_internal(self, path: str | Path) -> bool:
        try:
            return Path(path).resolve().parent == self.folder.resolve()
        except OSError:
            return False

    def new_path(self) -> Path:
        base = datetime.now().strftime("%Y%m%d_%H%M%S")
        path, n = self.folder / f"{base}.json", 2
        while path.exists():
            path, n = self.folder / f"{base}_{n}.json", n + 1
        return path

    # ---------- vínculos (arquivos importados de fora) ----------
    def _links_path(self) -> Path:
        return self.folder / LINKS_FILE

    def linked(self) -> list[Path]:
        try:
            data = json.loads(self._links_path().read_text(encoding="utf-8"))
            return [Path(p) for p in data.get("arquivos", []) if isinstance(p, str)]
        except (OSError, ValueError, AttributeError):
            return []

    def _save_links(self, paths: list[Path]) -> None:
        unique = list(dict.fromkeys(str(p) for p in paths))
        write_document(self._links_path(), {"versao": 1, "arquivos": unique})

    def link(self, path: str | Path) -> None:
        path = Path(path).resolve()
        if self.is_internal(path):
            return
        current = self.linked()
        if path not in [p.resolve() for p in current]:
            self._save_links(current + [path])

    def unlink(self, path: str | Path) -> None:
        target = Path(path).resolve()
        self._save_links([p for p in self.linked() if p.resolve() != target])

    # ---------- lista ----------
    def list(self) -> list[ChatEntry]:
        """Conversas da pasta + vinculadas que existem e são legíveis, mais recentes primeiro."""
        out: list[ChatEntry] = []
        paths = []
        if self.folder.is_dir():
            paths += [(p, False) for p in self.folder.glob("*.json") if not p.name.startswith("_")]
        paths += [(p, True) for p in self.linked() if p.is_file()]
        for p, external in paths:
            try:
                d = read_document(p)
            except ChatFileError:
                continue
            n = sum(1 for m in d["mensagens"] if m["role"] in ("user", "maddie"))
            out.append(ChatEntry(p, d.get("titulo") or p.stem, str(d.get("atualizada_em", "")), n, external))
        out.sort(key=lambda e: e.updated, reverse=True)
        return out

    def delete(self, path: str | Path) -> None:
        """Apaga uma conversa da pasta. Arquivo de fora só sai da lista (o original fica)."""
        path = Path(path)
        if self.is_internal(path):
            path.unlink(missing_ok=True)
        else:
            self.unlink(path)


# ---------- importação de .md exportado (v0.3) ----------
_MD_HEAD = re.compile(r"^\*\*(Você|Meddie|Maddie)\*\* \((\d{1,2}:\d{2})\)\s*$")
_MD_DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")


def import_markdown(path: str | Path) -> tuple[list[dict], dict, str]:
    """Converte um .md exportado em (mensagens, estado, título).

    O .md só tem o texto visível: o histórico volta com o texto do usuário como
    'enviado' e a resposta exibida como 'crua'. A conversa continua normalmente;
    só não traz notas de hora nem o resumo que existiam na RAM.
    """
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise ChatFileError(f"não consegui ler o arquivo: {exc}") from exc
    day = ""
    if lines and (m := _MD_DATE.search(lines[0])):
        day = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    blocks: list[list] = []
    for line in lines:
        m = _MD_HEAD.match(line)
        if m:
            blocks.append(["user" if m.group(1) == "Você" else "maddie", m.group(2), []])
        elif blocks:
            blocks[-1][2].append(line)
    if not blocks:
        raise ChatFileError("não encontrei mensagens no formato exportado pela Meddie")
    messages, context = [], []
    for role, hhmm, body in blocks:
        text = "\n".join(body).strip()
        if not text:
            continue
        messages.append({"role": role, "text": text, "time": hhmm.zfill(5), "date": day})
    i = 0
    while i < len(messages) - 1:
        a, b = messages[i], messages[i + 1]
        if a["role"] == "user" and b["role"] == "maddie":
            context.append({"user": a["text"], "assistant": b["text"], "sent": a["text"],
                            "raw": None, "hidden": False})
            i += 2
        else:
            i += 1
    first = next((m["text"] for m in messages if m["role"] == "user"), Path(path).stem)
    return messages, {"resumo": "", "esquecidas": 0, "contexto": context}, make_title(first)
