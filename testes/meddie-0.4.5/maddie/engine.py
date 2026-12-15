"""Motor da conversa: junta persona, memória, nota de data/hora, filtros e Ollama.

A interface (gui.py) e a avaliação (avaliacao/avaliar.py) usam esta mesma
classe, então o que é medido na avaliação é o que o app faz.

Ideia central de desempenho: o Ollama guarda o prompt já processado e só
avalia o que vem DEPOIS do trecho igual ao da requisição anterior. Por isso:
- `warm_up` processa a persona ao abrir o app (1ª mensagem: 28 s -> 3 s);
- o histórico é reenviado byte a byte como foi processado;
- resumo e extração de fatos usam prompts próprios e curtos, sem a persona
  (ver SUMMARY_SYSTEM e EXTRACT_SYSTEM); depois deles uma troca oculta devolve
  o cache à conversa.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

from . import __version__, config
from .config import Config
from .context import _local, needs_time_note, short_context, with_time_note
from .memory import ConversationMemory, estimate_tokens
from .memory_store import CATEGORIES, FactStore, validate_candidate
from .ollama_client import ChatStats, OllamaClient, OllamaError, ResponseCancelled
from .textfilter import EmojiFilter, has_emoji, strip_emoji
from .traces import TraceLog, stats_fields

NEW_MESSAGE_RESERVE = 400   # tokens guardados para a mensagem nova do usuário
MIN_HISTORY_BUDGET = 256
# v0.4.1: depois de um resumo que falhou, só tenta de novo quando o histórico crescer isto.
SUMMARY_RETRY_GROWTH = 600
URGENT_MARGIN = 800         # v0.4.1: a esta distância do teto físico a manutenção roda sem esperar ócio
PENDING_MAX_TEXTS = 60      # falas guardadas para extrair fatos depois
PENDING_RETRY_S = 600       # extração que falhou: nova tentativa depois disso
FALLBACK_MAX_LINES = 5      # falas guardadas quando é preciso esquecer sem resumo (total no resumo)
FALLBACK_LINE_CHARS = 120
FALLBACK_PREFIX = "Disse: "
THINK_MIN_PREDICT = 2048    # com "Pensar", raciocínio + resposta dividem este limite


# Trocas internas que aquecem o cache. Ficam no histórico (ocultas) porque alguns
# motores só reaproveitam o cache em continuação exata: o que foi processado
# precisa continuar no prompt, igualzinho.
OPENING = "[Aplicação: nova conversa iniciada em {quando}. Responda apenas: Pronta.]"
RESUME = "[Aplicação: a conversa continua de onde parou. Responda apenas: Certo.]"
REORGANIZED = "[Aplicação: a memória da conversa foi reorganizada. Responda apenas: Certo.]"
HIDDEN_MAX_TOKENS = 8

# O resumo usa um prompt PRÓPRIO, sem a persona. Motivo (medido em 14/11/2026, qwen3.5:4b):
# com a persona no prompt, o resumo incluía os exemplos de tom dela ("um dia longo",
# "começar a correr") como se fossem falas do usuário, mesmo com instrução em contrário.
SUMMARY_SYSTEM = ("Você resume trechos de conversa entre um usuário e a assistente Meddie. Escreva em "
                  "português, em terceira pessoa, usando só o que está no trecho. Não invente nada.")
# v0.4: o modelo escreve duas listas e o CÓDIGO junta os fatos com os do resumo anterior.
# Motivo (medido em 21/11/2026, caso J, 3 repetições): com "mantenha o resumo anterior" no
# prompt, o 2º resumo perdeu "mora em Curitiba" em 1 de 3 conversas, e os resumos tinham de
# 300 a 510 caracteres com detalhes inventados ("gata que gosta de luz").
SUMMARY_FACTS = "Fatos do usuário:"
SUMMARY_TOPICS = "Assuntos:"
SUMMARY_MAX_FACTS = 25
SUMMARY_INSTRUCTION = (
    "Escreva o resumo do trecho acima exatamente neste formato, com estes dois títulos:\n"
    f"{SUMMARY_FACTS}\n"
    "- um fato por linha: só o que o próprio usuário contou sobre si (nome, pessoas, animais, "
    "onde mora, trabalho, preferências, planos), com as palavras dele. Se não houver, escreva: - nenhum\n"
    f"{SUMMARY_TOPICS}\n"
    "- de 1 a 4 linhas curtas com os temas conversados, sem dizer quem afirmou o quê.\n"
    "Não acrescente nada que não esteja no trecho. Não cumprimente nem comente."
)


def _summary_sections(text: str) -> tuple[list[str], list[str]] | None:
    """Separa (fatos, assuntos) de um resumo no formato acima. None se o formato não bateu."""
    facts, topics, current = [], [], None
    for line in text.splitlines():
        s = line.strip()
        low = s.strip("*#_ ").rstrip(":").strip("*_ ").lower()  # "**Fatos do usuário:**", "## Assuntos"
        if low in ("fatos do usuário", "fatos do usuario"):
            current = facts
            continue
        if low == "assuntos":
            current = topics
            continue
        if current is None or not s:
            continue
        item = s.lstrip("-•* ").strip()
        if item and item.lower().rstrip(".") not in ("nenhum", "nenhuma", "nada"):
            current.append(item)
    if current is None:
        return None
    return facts, topics


def merge_summary(previous: str, new_text: str) -> str:
    """Resumo final: fatos antigos + novos (sem repetir) e só os assuntos mais recentes.

    Fatos nunca saem por decisão do modelo. Se o modelo não seguiu o formato, o resumo
    anterior é mantido inteiro e o texto novo vai depois dele.
    """
    new = _summary_sections(new_text)
    if new is None:
        return (previous + "\n" + new_text).strip() if previous else new_text.strip()
    old = _summary_sections(previous) if previous else ([], [])
    if old is None:  # resumo antigo sem formato: vira fato bruto para não perder nada
        old = ([" ".join(previous.split())], [])
    facts, seen = [], set()
    for f in old[0] + new[0]:
        key = " ".join(f.lower().rstrip(".").split())
        if key not in seen:
            seen.add(key)
            facts.append(f)
    facts = facts[-SUMMARY_MAX_FACTS:]
    topics = new[1][:4] or old[1][:4]
    lines = [SUMMARY_FACTS] + ([f"- {f}" for f in facts] or ["- nenhum"])
    lines += [SUMMARY_TOPICS] + ([f"- {t}" for t in topics] or ["- nenhum"])
    return "\n".join(lines)


def fallback_summary(user_texts: list[str]) -> str:
    """Resumo feito pelo CÓDIGO quando o modelo não resumiu e é obrigatório esquecer.

    Guarda as últimas falas do usuário do lote que sai (encurtadas). Pior que um resumo,
    melhor que perder tudo. Usado só quando o histórico chegou ao teto físico da janela.
    """
    items = [" ".join(t.split())[:FALLBACK_LINE_CHARS] for t in user_texts if t.strip()][-FALLBACK_MAX_LINES:]
    lines = [SUMMARY_FACTS] + ([f"- {FALLBACK_PREFIX}{t}" for t in items] or ["- nenhum"])
    return "\n".join(lines + [SUMMARY_TOPICS, "- nenhum"])


def merge_fallback(previous: str, user_texts: list[str]) -> str:
    """merge_summary com as falas do fallback, mantendo só as FALLBACK_MAX_LINES mais novas.

    Sem esse teto, cortes forçados seguidos fariam o resumo crescer até ocupar o histórico.
    """
    merged = merge_summary(previous, fallback_summary(user_texts))
    lines = merged.splitlines()
    said = [i for i, ln in enumerate(lines) if ln.startswith("- " + FALLBACK_PREFIX)]
    drop = set(said[:-FALLBACK_MAX_LINES]) if len(said) > FALLBACK_MAX_LINES else set()
    return "\n".join(ln for i, ln in enumerate(lines) if i not in drop)
# A extração também usa prompt próprio, sem a persona e só com as falas do usuário:
# é mais curta (a persona tem ~900 tokens) e o modelo não vê respostas da Meddie
# nem exemplos de tom para confundir com fatos.
EXTRACT_SYSTEM = ("Você extrai fatos duráveis sobre um usuário a partir das falas dele numa conversa. "
                  "Responda só com JSON. Não invente nada.")
EXTRACT_INSTRUCTION = (
    "Das falas acima, extraia os fatos sobre o usuário que valha a pena lembrar em outra conversa: "
    "nome, profissão, cidade, pessoas e animais próximos, gostos e preferências (inclusive como ele "
    "prefere ser atendido), planos e projetos em andamento.\n"
    "Regras:\n"
    "- Só o que o usuário afirmou sobre si mesmo.\n"
    "- Nada de perguntas que ele fez, de assuntos gerais, de dados temporários nem de opiniões "
    "sobre a assistente.\n"
    "- Nada de saúde, finanças, senhas, documentos, endereço ou telefone.\n"
    "- Escreva cada fato em terceira pessoa, começando por \"O usuário\".\n"
    "- Em trecho_fonte, copie exatamente a fala (ou parte dela) de onde o fato saiu.\n"
    "- categoria: identidade (nome, profissão, cidade), pessoas (família, amigos, animais), "
    "preferencias (gostos e preferências) ou contexto (planos e projetos atuais).\n"
    "- Se uma fala atualiza ou contradiz um fato já guardado (mudou de emprego, de cidade, de "
    "gosto), escreva o fato novo e ponha em substitui_id o id do fato antigo, por exemplo f-0001.\n"
    "- Se não houver nada a guardar, devolva a lista vazia.\n"
)
EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "fatos": {
            "type": "array",
            "maxItems": 8,
            "items": {
                "type": "object",
                "properties": {
                    "categoria": {"type": "string", "enum": list(CATEGORIES)},
                    "fato": {"type": "string"},
                    "trecho_fonte": {"type": "string"},
                    "substitui_id": {"type": "string"},
                },
                "required": ["categoria", "fato", "trecho_fonte"],
            },
        }
    },
    "required": ["fatos"],
}


@dataclass
class ReplyInfo:
    """Medições da última resposta (para a barra de estado e a avaliação)."""
    stats: ChatStats = field(default_factory=ChatStats)
    ttft_s: float = 0.0        # tempo até o primeiro pedaço de texto
    total_s: float = 0.0
    cancelled: bool = False
    emoji_removed: int = 0
    raw_reply: str = ""        # texto do modelo antes dos filtros
    reply: str = ""


@dataclass
class MaintenanceReport:
    dropped: int = 0
    summarized: bool = False
    facts: list = field(default_factory=list)      # [(fato, ação)]
    rejected: list = field(default_factory=list)   # [(candidato, motivo)]
    error: str = ""
    seconds: float = 0.0
    kept: bool = False        # v0.4.1: o resumo falhou e nada foi esquecido
    fallback: bool = False    # v0.4.1: teve de esquecer sem resumo do modelo (resumo feito pelo código)


class ChatSession:
    def __init__(self, cfg: Config, persona: str, base_dir: str | Path = ".",
                 client: OllamaClient | None = None):
        self.cfg = cfg
        self.persona = persona
        self.base_dir = Path(base_dir)
        self.client = client or OllamaClient(cfg)
        self.store = FactStore(config.project_path(self.base_dir, cfg.base_memory_file, "base_memory.file"),
                               cfg.base_memory_max_facts)
        self.memory = ConversationMemory(cfg.memory_max_tokens, cfg.memory_trim_ratio)
        self.traces = TraceLog(config.project_path(self.base_dir, cfg.traces_file, "traces.file"),
                               cfg.traces_enabled)
        self.last = ReplyInfo()
        self._last_note = None  # quando a última nota de data/hora foi enviada
        self._retry_tokens = 0  # resumo falhou: não tentar de novo antes de o histórico chegar aqui
        # v0.4.1: falas que saíram da memória numa manutenção urgente e ainda não passaram pela
        # extração de fatos. Só em RAM; a extração roda quando o app fica ocioso.
        self.pending_fact_texts: list[str] = []
        self._pending_retry_at = 0.0
        self._deferred_retry_at = 0.0  # resumo das trocas adiadas falhou: espera antes de tentar de novo
        self.system_prompt = persona
        self.refresh_system()

    # ---------- configuração e prompt de sistema ----------
    def set_config(self, cfg: Config) -> None:
        """Troca a configuração sem mexer no prompt de sistema (isso é do refresh_system)."""
        self.cfg = cfg
        self.client.cfg = cfg
        self.store.path = config.project_path(self.base_dir, cfg.base_memory_file, "base_memory.file")
        self.store.max_facts = cfg.base_memory_max_facts
        self.memory.trim_ratio = cfg.memory_trim_ratio
        self.memory.max_tokens = self.history_budget()
        self.traces.path = config.project_path(self.base_dir, cfg.traces_file, "traces.file")
        self.traces.enabled = cfg.traces_enabled

    def _trace(self, kind: str, stats: ChatStats | None = None, **extra) -> None:
        """Registro de métricas: só números e rótulos fixos, nunca texto da conversa."""
        fields = stats_fields(stats) if stats is not None else {}
        self.traces.write(kind, versao=__version__, modelo=self.cfg.model, **fields, **extra)

    def refresh_system(self) -> bool:
        """Remonta o prompt de sistema (persona + fatos da memória base). True se mudou.

        Chamado no início, ao abrir chats e ao alterar permissões. Trocar o prompt no
        meio da conversa obrigaria o Ollama a reprocessar tudo.
        """
        block = ""
        if self.cfg.base_memory_enabled:
            self.store.load()
            block = self.store.prompt_block()
        new = self.persona + ("\n\n" + block if block else "")
        changed = new != self.system_prompt
        self.system_prompt = new
        self.memory.max_tokens = self.history_budget()
        return changed

    def _output_reserve(self):
        return self.cfg.num_predict if self.cfg.num_predict > 0 else min(1024, self.cfg.num_ctx // 4)

    def history_budget(self) -> int:
        """Tokens que o histórico pode ocupar sem estourar a janela de contexto."""
        free = (self.cfg.num_ctx - self._output_reserve()
                - estimate_tokens(self.system_prompt) - NEW_MESSAGE_RESERVE)
        return max(MIN_HISTORY_BUDGET, min(self.cfg.memory_max_tokens, free))

    def hard_budget(self) -> int:
        """Teto físico do histórico: acima disso o Ollama cortaria o começo do prompt sem avisar.

        Entre `history_budget` (teto normal) e este valor o histórico pode crescer enquanto
        a manutenção espera um momento ocioso ou depois de um resumo que falhou.
        """
        free = (self.cfg.num_ctx - self._output_reserve()
                - estimate_tokens(self.system_prompt) - NEW_MESSAGE_RESERVE)
        return max(self.history_budget(), free)

    def _forced_trim(self) -> int:
        """Esquece o excesso SEM chamar o modelo, guardando as falas do usuário (fallback_summary)."""
        gone = self.memory.drop_oldest(self.memory.overflow_count())
        texts = [ex.user for ex in gone if not ex.hidden]
        if texts and self.cfg.memory_summarize:
            self.memory.summary = merge_fallback(self.memory.summary, texts)
        self._retry_tokens = 0
        self._trace("corte_forcado", esquecidas=len(texts), historico_tokens=self.memory.tokens())
        return len(gone)

    # ---------- aquecimento ----------
    def warm_up(self, cancelled: Callable[[], bool] = lambda: False, now=None) -> ChatStats:
        """Carrega o modelo e deixa persona + histórico processados no cache do Ollama.

        Faz isso com uma troca interna de verdade ("Responda apenas: Pronta."), que
        fica oculta no histórico. Assim a 1ª mensagem do usuário é continuação exata
        do que já está no cache, e funciona também nos motores que não conseguem
        reaproveitar o cache a partir do meio (medido no qwen3.5: 27 s -> 0,6 s).
        """
        t0 = time.perf_counter()
        if len(self.memory) == 0 and not self.memory.summary:
            self.memory.drop_hidden()          # abertura antiga (se houver) é refeita com a hora de agora
            now = _local(now)
            stats = self._hidden_exchange(OPENING.format(quando=short_context(now)), cancelled)
            self._last_note = now              # a abertura já informa data e hora
            kind = "abertura"
        else:
            stats = self._hidden_exchange(RESUME, cancelled)
            kind = "retomada"
        self._trace("preparo", stats, situacao=kind, total_s=time.perf_counter() - t0,
                    fria=stats.load_s > 0.5, historico_tokens=self.memory.tokens())
        return stats

    def _hidden_exchange(self, text: str, cancelled: Callable[[], bool] = lambda: False) -> ChatStats:
        stats = ChatStats()
        reply = self.client.chat_once(
            self.memory.build_messages(self.system_prompt, text), cancelled=cancelled, stats=stats,
            options={"num_predict": HIDDEN_MAX_TOKENS, "temperature": 0.0})
        if reply.strip():
            self.memory.add_exchange(text, reply, text, auto_trim=False, hidden=True)
        return stats

    # ---------- conversa ----------
    def _user_uses_emoji(self, new_text: str) -> bool:
        return has_emoji(new_text) or any(has_emoji(t) for t in self.memory.user_texts())

    def reply(self, user_text: str, cancelled: Callable[[], bool] = lambda: False,
              now=None, think: bool = False,
              on_thinking: Callable[[int], None] | None = None,
              queued_s: float = 0.0, output_limit: int | None = None) -> Iterator[str]:
        """Envia a mensagem e gera os pedaços da resposta. Ao terminar, guarda a troca.

        Se for interrompida (ResponseCancelled), guarda o que já tinha sido escrito.
        Em erro do Ollama, nada é guardado.

        `queued_s`: quanto a mensagem esperou na fila antes de chegar aqui (só para o registro).

        `think`: o modelo raciocina antes de responder. O raciocínio não vai para a tela nem
        para o histórico; `on_thinking` recebe quantos caracteres de raciocínio já chegaram.
        NÃO exposto na interface: medido em 21/11/2026 (qwen3.5:4b, CPU, na bateria), uma conta
        de 2 passos gastou os 2.048 tokens raciocinando (449 s) e terminou sem resposta. O cache
        não quebrou (a mensagem seguinte começou em 1,4 s). Fica para avaliação ou hardware maior.
        """
        if self.memory.tokens() > self.hard_budget():  # manutenção não rodou ou falhou: corte de segurança
            self._forced_trim()
        now = _local(now)
        noted = needs_time_note(user_text, self._last_note, now)
        sent = with_time_note(user_text, now) if noted else user_text
        reserve = output_limit if output_limit and output_limit > 0 else self._output_reserve()
        room = self.cfg.num_ctx - reserve - estimate_tokens(self.system_prompt) - estimate_tokens(sent) - 96
        if room < 0:
            raise OllamaError("A mensagem excede o contexto. Divida o texto ou aumente a janela.")
        if self.memory.tokens() > room:
            self.memory.defer_oldest(self.memory.count_to_fit(room))
        if self.memory.tokens() > room:
            raise OllamaError("A última troca e o pedido não cabem juntos. Aumente o contexto ou abra outra conversa.")
        if noted:
            self._last_note = now
        messages = self.memory.build_messages(self.system_prompt, sent)
        info = ReplyInfo()
        self.last = info
        filt = EmojiFilter() if self.cfg.strip_emoji and not self._user_uses_emoji(user_text) else None
        raw: list[str] = []
        shown: list[str] = []
        t0 = time.perf_counter()

        def commit() -> None:
            info.total_s = time.perf_counter() - t0
            info.raw_reply = "".join(raw)
            info.reply = "".join(shown)
            info.emoji_removed = filt.removed if filt else 0
            if info.reply.strip():
                self.memory.add_exchange(user_text, info.reply, sent, auto_trim=False, raw=info.raw_reply)
            st = info.stats
            self._trace("resposta", st, primeiro_token_s=info.ttft_s, total_s=info.total_s,
                        fila_s=queued_s, fria=st.load_s > 0.5,
                        releu_historico=None if st.cached_tokens is None else st.cached_tokens == 0,
                        nota_hora=noted, interrompida=info.cancelled,
                        historico_tokens=self.memory.tokens())

        extra = {}
        if output_limit is not None:
            extra["options"] = {"num_predict": output_limit}
        if think:  # o raciocínio conta no limite de tokens: folga para sobrar resposta
            extra = {"think": True, "on_thinking": on_thinking}
            if self.cfg.num_predict != -1:
                extra["options"] = {"num_predict": max(self.cfg.num_predict, THINK_MIN_PREDICT)}
        try:
            for chunk in self.client.chat_stream(messages, cancelled=cancelled, stats=info.stats, **extra):
                raw.append(chunk)
                out = filt.feed(chunk) if filt else chunk
                if out:
                    if not shown:
                        out = out.lstrip()
                        if not out:
                            continue
                        info.ttft_s = time.perf_counter() - t0
                    shown.append(out)
                    yield out
        except ResponseCancelled:
            info.cancelled = True
            commit()
            raise
        commit()

    def pop_last(self) -> str | None:
        """Desfaz a última troca e devolve o texto do usuário (para 'Regenerar')."""
        ex = self.memory.pop_last()
        if ex is not None and ex.sent != ex.user:
            self._last_note = None  # a nota saiu junto: a próxima mensagem leva outra
        return ex.user if ex else None

    def clear(self) -> bool:
        """Nova conversa. Devolve True se o prompt de sistema mudou (fatos novos na memória base)."""
        self.memory.clear()
        self.pending_fact_texts.clear()
        self._last_note = None
        self._retry_tokens = 0
        self.last = ReplyInfo()
        return self.refresh_system()

    # ---------- conversas salvas (v0.4) ----------
    def export_state(self) -> dict:
        """Tudo que o modelo precisa para continuar a conversa depois de reaberta."""
        state = {"resumo": self.memory.summary, "esquecidas": self.memory.dropped,
                 "contexto": self.memory.to_dicts()}
        if self.memory.deferred:  # v0.4.1: fora do prompt, ainda sem resumo; não pode se perder
            state["adiadas"] = self.memory.deferred_dicts()
        return state

    def load_state(self, state: dict) -> None:
        """Carrega uma conversa salva (o aquecimento seguinte reprocessa o histórico).

        Levanta ValueError se o estado for inválido; nesse caso nada muda.
        """
        if not isinstance(state, dict):
            raise ValueError("estado de conversa inválido")
        self.memory.load_dicts(state.get("contexto", []), state.get("resumo", "") or "",
                               state.get("esquecidas", 0) or 0, state.get("adiadas") or [])
        self.pending_fact_texts.clear()
        self._last_note = None  # tempo passou desde a última nota: a próxima mensagem leva outra
        self._retry_tokens = 0
        self._deferred_retry_at = 0.0
        self.last = ReplyInfo()
        self.refresh_system()
        self.shorten_for_resume()

    def _summary_reserve(self) -> int:
        """Espaço que o resumo novo pode ocupar (para a compactação caber no alvo)."""
        return self.cfg.summary_max_tokens if self.cfg.memory_summarize else 0

    def _resume_target(self) -> int:
        return max(MIN_HISTORY_BUDGET, self.cfg.resume_max_tokens - self._summary_reserve())

    def shorten_for_resume(self) -> int:
        """v0.4.1: deixa no prompt só o resumo + as trocas recentes que cabem em resume_max_tokens.

        As mais antigas vão para `memory.deferred` (nada é apagado: continuam na conversa salva)
        e entram no resumo quando o app ficar ocioso. Reabrir passa a reler só o recente.
        """
        before = self.memory.tokens()
        if before <= self.cfg.resume_max_tokens:
            return 0
        moved = self.memory.defer_oldest(self.memory.count_to_fit(self._resume_target()))
        self._trace("retomada_curta", tokens_antes=before, tokens_depois=self.memory.tokens(),
                    adiadas=len(self.memory.deferred))
        return len(moved)

    # ---------- manutenção da memória (rodar com o app ocioso) ----------
    def maintenance_urgent(self) -> bool:
        """Histórico perto do teto físico: organizar já, sem esperar o app ficar ocioso."""
        return self.maintenance_due() and self.memory.tokens() > self.hard_budget() - URGENT_MARGIN

    def compaction_due(self) -> bool:
        """Histórico maior que o da retomada curta (compactar depois de muito tempo parado)."""
        return (self.cfg.idle_compact_s > 0 and self.memory.tokens() > self.cfg.resume_max_tokens
                and self.memory.count_to_fit(self._resume_target()) > 0)

    def has_idle_work(self, compact: bool = False) -> bool:
        """Algo para fazer quando o usuário parar de escrever (manutenção, resumo ou extração adiados).

        `compact`: o app está parado há idle_compact_s; vale compactar para a retomada curta.
        """
        now = time.monotonic()
        pending = (self.cfg.base_memory_enabled and bool(self.pending_fact_texts)
                   and now >= self._pending_retry_at)
        deferred = bool(self.memory.deferred) and now >= self._deferred_retry_at
        return (self.maintenance_due() or pending or deferred
                or (compact and now >= self._deferred_retry_at and self.compaction_due()))

    def idle_work(self, cancelled: Callable[[], bool] = lambda: False,
                  compact: bool = False) -> MaintenanceReport:
        """Roda com o app ocioso: manutenção, resumo das adiadas, compactação ou extração adiada."""
        if self.maintenance_due():
            return self.maintain(cancelled=cancelled, extract=True)
        if compact and self.compaction_due():
            return self.maintain(cancelled=cancelled, extract=True, target=self.cfg.resume_max_tokens)
        if self.memory.deferred:
            return self.maintain(cancelled=cancelled, extract=True, target=10**9)  # só as adiadas
        rep = MaintenanceReport()
        t0 = time.perf_counter()
        self._extract_pending_into(rep, [], cancelled)
        try:  # a extração usou outro prompt: devolve o cache à conversa enquanto ainda está ocioso
            self._hidden_exchange(RESUME, cancelled)
        except ResponseCancelled:
            raise
        except OllamaError as exc:
            rep.error = (rep.error + "; " if rep.error else "") + f"reaquecimento falhou: {exc}"
        rep.seconds = time.perf_counter() - t0
        self._trace("extracao_ociosa", total_s=rep.seconds, fatos=len(rep.facts), erro=bool(rep.error))
        return rep

    def _extract_pending_into(self, rep: MaintenanceReport, batch: list[str],
                              cancelled: Callable[[], bool]) -> None:
        texts = self.pending_fact_texts + batch
        if not texts:
            return
        try:
            rep.facts, rep.rejected = self._extract_texts(texts, cancelled)
            self.pending_fact_texts = []
        except ResponseCancelled:
            raise
        except (OllamaError, OSError) as exc:
            rep.error = f"extração de fatos falhou: {exc}"
            self._pending_retry_at = time.monotonic() + PENDING_RETRY_S

    def maintenance_due(self) -> bool:
        if not (self.memory.over_budget() and self.memory.overflow_count() > 0):
            return False
        # Depois de um resumo que falhou, espera o histórico crescer (ou chegar perto do teto).
        tokens = self.memory.tokens()
        return tokens >= self._retry_tokens or tokens > self.hard_budget() - SUMMARY_RETRY_GROWTH

    def maintain(self, cancelled: Callable[[], bool] = lambda: False,
                 rewarm: bool = True, extract: bool = True, target: int | None = None) -> MaintenanceReport:
        """Resume (e, se ligado, extrai fatos de) o lote antigo, esquece-o e reaquece o cache.

        Custo: o histórico que sobra é reprocessado inteiro (1 a 3 min em CPU). v0.4.1: a
        interface chama isto quando o app fica ocioso (idle_work), ou já, se for urgente.
        `extract=False` (urgente): as falas que saem ficam em `pending_fact_texts` para a
        extração rodar depois, fora do caminho da resposta.
        `target` (v0.4.1): em vez do corte normal, reduz o histórico até caber em `target` tokens
        (compactação para a retomada curta). As trocas adiadas (`memory.deferred`) sempre entram
        no mesmo resumo, antes do lote.
        """
        rep = MaintenanceReport()
        t0 = time.perf_counter()
        n = (self.memory.overflow_count() if target is None
             else self.memory.count_to_fit(max(MIN_HISTORY_BUDGET, target - self._summary_reserve())))
        waiting = list(self.memory.deferred)
        if n == 0 and not waiting:
            return rep
        waiting_texts = [ex.user for ex in waiting if not ex.hidden]
        times = {}
        if self.cfg.base_memory_enabled and extract:
            t1 = time.perf_counter()
            self._extract_pending_into(rep, waiting_texts + self.memory.user_texts(n), cancelled)
            times["extracao_s"] = time.perf_counter() - t1
        summary = ""
        failed = False
        if self.cfg.memory_summarize:
            t1 = time.perf_counter()
            try:
                summary = self._summarize(upto=n, cancelled=cancelled,
                                          before=[(ex.user, ex.assistant) for ex in waiting if not ex.hidden])
            except ResponseCancelled:
                raise
            except OllamaError as exc:
                rep.error = (rep.error + "; " if rep.error else "") + f"resumo falhou: {exc}"
            times["resumo_s"] = time.perf_counter() - t1
            failed = not summary
        if cancelled():
            raise ResponseCancelled("Manutenção interrompida.")
        if failed and self.memory.tokens() <= self.hard_budget():
            # v0.4.1: sem resumo, nada é esquecido enquanto couber na janela; tenta de novo depois.
            rep.kept = True
            self._retry_tokens = self.memory.tokens() + SUMMARY_RETRY_GROWTH
            self._deferred_retry_at = time.monotonic() + PENDING_RETRY_S
            if "resumo falhou" not in rep.error:
                rep.error = (rep.error + "; " if rep.error else "") + "resumo falhou: resposta vazia ou sem estrutura"
            rep.error += " (nada foi esquecido; nova tentativa mais tarde)"
        else:
            gone = self.memory.take_deferred() + self.memory.drop_oldest(n)
            rep.dropped = len(gone)
            gone_texts = [ex.user for ex in gone if not ex.hidden]
            if self.cfg.base_memory_enabled and not extract:
                self.pending_fact_texts = (self.pending_fact_texts + gone_texts)[-PENDING_MAX_TEXTS:]
            if failed:  # no teto da janela: esquecer é obrigatório; guarda as falas do usuário
                summary = merge_fallback(self.memory.summary, gone_texts)
                rep.fallback = True
            if summary:
                self.memory.summary = summary
                rep.summarized = not failed
            self._retry_tokens = 0
        if rewarm and not failed:
            t1 = time.perf_counter()
            try:
                self._hidden_exchange(REORGANIZED, cancelled)
            except ResponseCancelled:
                raise
            except OllamaError as exc:
                rep.error = (rep.error + "; " if rep.error else "") + f"reaquecimento falhou: {exc}"
            times["reaquecimento_s"] = time.perf_counter() - t1
        rep.seconds = time.perf_counter() - t0
        self._trace("manutencao", total_s=rep.seconds, esquecidas=rep.dropped, resumiu=rep.summarized,
                    manteve=rep.kept, resumo_do_codigo=rep.fallback,
                    fatos=len(rep.facts), erro=bool(rep.error), historico_tokens=self.memory.tokens(), **times)
        return rep

    def _summarize(self, upto: int, cancelled: Callable[[], bool],
                   before: list[tuple[str, str]] | None = None) -> str:
        """Resume o lote que vai sair e junta com o resumo anterior (ver merge_summary).

        `before`: trocas adiadas (mais antigas que o lote) que entram no mesmo resumo.
        """
        parts = []
        lines = []
        for user, assistant in (before or []) + self.memory.visible_pairs(upto):
            lines += [f"Usuário: {user.strip()}", f"Meddie: {assistant.strip()}"]
        parts.append("Trecho da conversa:\n" + "\n".join(lines))
        parts.append(SUMMARY_INSTRUCTION)
        messages = [{"role": "system", "content": SUMMARY_SYSTEM},
                    {"role": "user", "content": "\n\n".join(parts)}]
        text = self.client.chat_once(
            messages, cancelled=cancelled,
            options={"num_predict": self.cfg.summary_max_tokens, "temperature": 0.2})
        text = strip_emoji(text).strip()
        if not text or _summary_sections(text) is None:
            return ""  # v0.4.1: resposta vazia é falha (antes esquecia o lote sem resumo novo)
        return merge_summary(self.memory.summary, text)

    # ---------- memória base ----------
    def extract_facts(self, cancelled: Callable[[], bool] = lambda: False) -> tuple[list, list]:
        """Extrai fatos da conversa inteira (botão 'Guardar fatos desta conversa')."""
        if not self.cfg.base_memory_enabled:
            raise OllamaError("A memória permanente está desligada.")
        t0 = time.perf_counter()
        result = self._extract(upto=None, cancelled=cancelled)
        self._trace("extracao", total_s=time.perf_counter() - t0, fatos=len(result[0]))
        try:  # o pedido de extração ficou no cache; a retomada devolve o cache à conversa
            self._hidden_exchange(RESUME, cancelled)
        except ResponseCancelled:
            raise
        except OllamaError:
            pass
        return result

    def _extract(self, upto: int | None, cancelled: Callable[[], bool]) -> tuple[list, list]:
        return self._extract_texts(self.memory.user_texts(upto), cancelled)

    def _extract_texts(self, user_texts: list[str], cancelled: Callable[[], bool]) -> tuple[list, list]:
        if not user_texts:
            return [], []
        self.store.load()
        if self.store.load_error:
            raise OSError(self.store.load_error)
        known = "\n".join(f"- [{f['id']}] {f['fato']}" for f in self.store.facts) or "(nenhum)"
        falas = "\n".join(f"{i}. {' '.join(t.split())}" for i, t in enumerate(user_texts, 1))
        messages = [
            {"role": "system", "content": EXTRACT_SYSTEM},
            {"role": "user", "content": f"Falas do usuário:\n{falas}\n\n{EXTRACT_INSTRUCTION}\n"
                                        f"Fatos já guardados (não repita):\n{known}\n\nResponda em JSON."},
        ]
        raw = self.client.chat_once(messages, fmt=EXTRACT_SCHEMA, cancelled=cancelled,
                                    options={"num_predict": 600, "temperature": 0.1})
        return self.apply_candidates(parse_candidates(raw), user_texts)

    def apply_candidates(self, candidates: list, user_texts: list[str]) -> tuple[list, list]:
        """Valida e grava candidatos. Devolve ([(fato, ação)], [(candidato, motivo)])."""
        accepted, rejected = [], []
        for cand in candidates:
            ok, reason = validate_candidate(cand, user_texts)
            if not ok:
                rejected.append((cand, reason))
                continue
            fact, action = self.store.add(
                str(cand["categoria"]).strip().lower(), str(cand["fato"]),
                str(cand["trecho_fonte"]).strip(), str(cand.get("substitui_id") or "") or None)
            if action in ("novo", "atualizado"):
                accepted.append((fact, action))
            elif action == "conflito":
                rejected.append((cand, "proteção de fato manual"))
            elif action == "cheio":
                rejected.append((cand, "memória base cheia"))
        if accepted:
            self.store.save()
        return accepted, rejected


def parse_candidates(raw: str) -> list:
    """Lê a lista 'fatos' do JSON devolvido pelo modelo (tolerante a lixo em volta)."""
    raw = raw.strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return []
    try:
        data = json.loads(raw[start:end + 1])
    except json.JSONDecodeError:
        return []
    facts = data.get("fatos", []) if isinstance(data, dict) else []
    return [f for f in facts if isinstance(f, dict)] if isinstance(facts, list) else []
