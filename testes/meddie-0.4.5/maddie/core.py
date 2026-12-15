"""Núcleo independente do Tk. Eventos pertencem a uma única geração."""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from uuid import uuid4

from .engine import ChatSession, ReplyInfo
from .ollama_client import ResponseCancelled, OllamaError
from .router import normalize, route
from .speech_text import SentenceBuffer


def uid():
    return uuid4().hex


@dataclass(frozen=True)
class Turn:
    session_id: str
    conversation_id: str
    message_id: str = field(default_factory=uid)
    generation_id: str = field(default_factory=uid)


@dataclass(frozen=True)
class Event:
    turn: Turn
    kind: str
    data: object


LIMITS = {"rápida": 96, "natural": 192, "explicação": 512, "análise": 1024}


def budget(cfg, text, voice=False):
    if cfg.answer_profile == "livre":
        return cfg.num_predict
    plain = normalize(text)
    if re.search(r"\b(analise extensa|em profundidade|relatorio completo|analise detalhada)\b", plain):
        return 1024
    if re.search(r"\b(explique|detalhe|passo a passo|em detalhes|desenvolva)\b", plain):
        return max(512, LIMITS[cfg.answer_profile])
    return 96 if voice and cfg.answer_profile == "natural" else LIMITS[cfg.answer_profile]


class Conversation:
    def __init__(self, session: ChatSession):
        self.session = session
        self.session_id = uid()
        self.conversation_id = uid()
        self.active = None
        self.gate = threading.Lock()
        self.stop_requested = threading.Event()

    def reserve(self):
        if not self.gate.acquire(blocking=False):
            raise RuntimeError("Já há uma resposta em andamento.")
        self.stop_requested.clear()
        self.active = Turn(self.session_id, self.conversation_id)
        return self.active

    def cancel(self):
        self.stop_requested.set()
        self.session.client.cancel()

    def events(self, text, voice=False, queued_s=0.0, turn=None):
        """Use diretamente em clientes sem janela ou com reserve() antes da thread."""
        turn = turn or self.reserve()
        if self.active != turn:
            raise ValueError("Geração inválida")
        session = self.session
        started = time.perf_counter()
        parts = SentenceBuffer()
        first = False
        chunks = []
        try:
            if self.stop_requested.is_set():
                yield Event(turn, "stopped", ReplyInfo(cancelled=True))
                return
            intent = route(text)
            if intent and intent.action != "answer":
                yield Event(turn, "command", intent.action)
                return
            if intent:
                session.memory.add_exchange(text, intent.reply, text, auto_trim=False)
                elapsed = time.perf_counter() - started
                session.last = ReplyInfo(reply=intent.reply, raw_reply=intent.reply, ttft_s=elapsed, total_s=elapsed)
                session._trace("local", total_s=elapsed, fila_s=queued_s)
                stream = (intent.reply,)
            else:
                stream = session.reply(text, cancelled=self.stop_requested.is_set, queued_s=queued_s,
                                       output_limit=budget(session.cfg, text, voice))
            for chunk in stream:
                chunks.append(chunk)
                yield Event(turn, "chunk", chunk)
                if not first and parts.feed(chunk):
                    first = True
                    yield Event(turn, "first_sentence", time.perf_counter() - started)
            if not first and chunks:
                yield Event(turn, "first_sentence", time.perf_counter() - started)
            yield Event(turn, "done", session.last)
        except ResponseCancelled:
            yield Event(turn, "stopped", session.last)
        except OllamaError as exc:
            yield Event(turn, "partial", ("".join(chunks), str(exc)))
        except Exception as exc:
            yield Event(turn, "partial", ("".join(chunks), f"Falha local ({type(exc).__name__})."))
        finally:
            self.active = None
            self.gate.release()

