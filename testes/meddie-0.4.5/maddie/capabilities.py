"""Contrato interno das capacidades explícitas da Meddie."""

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Generic, TypeVar


class TaskState(str, Enum):
    DRAFT = "RASCUNHO"
    APPROVED = "APROVADA"
    WAITING = "AGUARDANDO"
    RUNNING = "EXECUTANDO"
    COMPLETED = "CONCLUÍDA"
    CANCELLED = "CANCELADA"
    FAILED = "FALHOU"
    REVOKED = "REVOGADA"


Request = TypeVar("Request")
Result = TypeVar("Result")


@dataclass(frozen=True)
class Capability(Generic[Request, Result]):
    identifier: str
    description: str
    permissions: tuple[str, ...]
    available: Callable[[], bool]
    execute: Callable[[Request], Result]
    state: Callable[[Request], TaskState]
    cancel: Callable[[Request], None]
    timeout_s: int
