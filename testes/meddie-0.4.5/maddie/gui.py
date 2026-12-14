"""Interface Tkinter da Meddie: barra lateral com conversas salvas, conversa com markdown,
ajustes e memória.

Regras de concorrência: a rede roda em threads; elas só falam com a interface
pela fila `self.events`. Só uma tarefa de modelo roda por vez (preparar,
responder, organizar memória ou extrair fatos); o estado da janela diz qual.
A thread do Tk faz o retrato do histórico. Uma fila serial grava os arquivos.
"""

from __future__ import annotations

import queue
import sqlite3
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from . import __version__, chats, config as config_mod, markdown_lite, power
from .config import PROFILES, Config, ConfigError
from .central import CentralStore
from .desktop_ui import DesktopIntegration
from .engine import ChatSession
from .memory import estimate_tokens
from .ollama_client import OllamaError, ResponseCancelled
from .system_paths import open_in_file_manager

from .layout import LayoutMixin, THEMES, FAMILY, MONO, set_titlebar
from .advanced import AdvancedMixin
from .core import uid
from .session_ui import SessionMixin

STATUS = {
    "disponivel": ("Disponível", "ok"),
    "carregando": ("Preparando", "warn"),
    "respondendo": ("Respondendo", "accent"),
    "organizando": ("Organizando memória", "warn"),
    "indisponivel": ("Indisponível", "muted"),
}
BUSY = ("carregando", "respondendo", "organizando")

RECHECK_MS = 5000
POLL_MS = 30
TICK_MS = 500
POWER_MS = 30000
IDLE_WORK_S = 45   # v0.4.1: manutenção/extração só depois deste tempo sem digitar nem enviar
def num(value: float, digits: int = 1) -> str:
    """Número com vírgula decimal."""
    return f"{value:.{digits}f}".replace(".", ",")


def enable_dpi_awareness() -> None:
    """Texto nítido em telas com escala > 100% (Windows). Ignorado em outros sistemas."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


class MaddieApp(SessionMixin, AdvancedMixin, LayoutMixin):
    def __init__(self, root: tk.Tk, cfg: Config, persona: str, base_dir: Path):
        self.root = root
        self.cfg = cfg
        self.base_dir = Path(base_dir)
        self.config_path = self.base_dir / "config.json"
        self.session = ChatSession(cfg, persona, self.base_dir)
        self.client = self.session.client
        self.events: queue.Queue = queue.Queue()
        self._init_controller()
        self.transcript: list[dict] = []
        self.state = "indisponivel"
        self.closing = False
        self.pending: str | None = None      # mensagem enviada enquanto o modelo se preparava
        self._pending_since = 0.0            # quando a mensagem da fila foi enviada (métrica)
        self._t_open = time.perf_counter()   # abertura do app (métrica: até ficar pronta)
        self._ready_traced = False
        self._last_activity = time.perf_counter()  # última tecla ou envio (adiar manutenção)
        self._recheck_job = None
        self._last_error = None
        self._t_state = time.perf_counter()
        self._streaming = False
        self._placeholder = False
        self._dialogs: dict[str, tk.Toplevel] = {}
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        # Conversas salvas (v0.4)
        self.chat_store = chats.ChatStore(config_mod.project_path(self.base_dir, cfg.chats_dir, "chats.dir"))
        self.chat_path: Path | None = None     # arquivo da conversa aberta (None = ainda não gravada)
        self.chat_created = ""
        self.chat_title = ""
        self._chat_entries: list[chats.ChatEntry] = []
        self._save_error = ""
        self._tray_checked = False
        self._on_battery: bool | None = None

        root.title(f"Meddie I.A. {__version__}")
        w = min(self.px(cfg.ui_width), root.winfo_screenwidth() - 40)
        h = min(self.px(cfg.ui_height), root.winfo_screenheight() - 80)
        root.geometry(f"{w}x{h}")
        root.minsize(self.px(700), self.px(480))
        self._build_ui()
        self.desktop = DesktopIntegration(self)
        root.protocol("WM_DELETE_WINDOW", self.desktop.close_window)
        if self.session.store.load_error:
            self._note(self.session.store.load_error, "error")
        self._set_state("carregando")
        self.root.bind("<Unmap>", self._on_minimize, add="+")
        self.root.after(POLL_MS, self._poll_events)
        self.root.after(TICK_MS, self._tick)
        self._check_power()
        self.root.after_idle(self._first_frame)
        self._central_stop = threading.Event()
        threading.Thread(target=self._watch_central, name="meddie-central", daemon=True).start()

    # ---------------- utilidades ----------------
    def px(self, n: int) -> int:
        return int(round(n * self.scale))

    @property
    def c(self) -> dict:
        return THEMES[self.cfg.ui_theme]

    def font(self, delta: int = 0, *style: str, family: str = FAMILY) -> tuple:
        return (family, self.cfg.ui_font_size + delta, *style)

    # ---------------- construção ----------------
    def rebuild(self) -> None:
        """Refaz a janela (tema ou fonte mudaram) mantendo a conversa e o texto digitado."""
        draft = self.entry.get("1.0", "end-1c")
        self.body.destroy()
        self._build_ui()
        self.entry.insert("1.0", draft)
        if self._streaming:  # resposta em andamento: recria a região; o texto volta inteiro ao terminar
            with self._edit():
                self._insert("Meddie", "maddie_name")
                self._insert(f"   {datetime.now():%H:%M}\n", "time")
                self.chat.mark_set("reply_start", "end-1c")
                self.chat.mark_gravity("reply_start", "left")
                self._insert("escrevendo…", "maddie", "muted")
            self._placeholder = True
        self._set_state(self.state)

    # ---------------- conversa: desenho ----------------
    def _insert(self, text: str, *tags: str) -> None:
        self.chat.insert("end", text, tags)

    def _edit(self):
        """Contexto para alterar a área de conversa (que fica somente leitura)."""
        app = self

        class _Ctx:
            def __enter__(self_inner):
                app.chat.configure(state="normal")

            def __exit__(self_inner, *exc):
                app.chat.configure(state="disabled")
        return _Ctx()

    def _render_all(self) -> None:
        with self._edit():
            self.chat.delete("1.0", "end")
            if not self.transcript:
                self._insert("Olá. Sobre o que vamos conversar?\n", "welcome")
                self._insert("As conversas ficam salvas neste computador, a cada mensagem.\n"
                             if self.cfg.chats_save else
                             "A conversa fica só na memória do computador e some ao fechar.\n", "welcome2")
            for entry in self.transcript:
                self._draw_entry(entry)
        self.chat.see("end")

    @staticmethod
    def _when(e: dict) -> str:
        """Hora da mensagem; mensagens de outro dia (conversa reaberta) mostram também a data."""
        t, day = e.get("time", ""), e.get("date", "")
        if day and day != datetime.now().strftime("%Y-%m-%d") and len(day) == 10:
            return f"{day[8:10]}/{day[5:7]} {t}"
        return t

    def _draw_entry(self, e: dict) -> None:
        role = e["role"]
        if role == "user":
            self._insert("Você", "user_name")
            self._insert(f"   {self._when(e)}\n", "time")
            self._insert(e["text"].rstrip() + "\n", "user")
        elif role == "maddie":
            self._insert("Meddie", "maddie_name")
            self._insert(f"   {self._when(e)}\n", "time")
            self._draw_reply_body(e)
        else:
            self._insert(e["text"].rstrip() + "\n", "error" if role == "error" else "note")

    def _draw_reply_body(self, e: dict) -> None:
        for text, tags in markdown_lite.parse(e["text"].rstrip(), "maddie"):
            self._insert(text, *tags)
        self._insert("\n", "maddie")
        if e.get("stats") and self.cfg.ui_show_stats:
            self._insert(e["stats"] + "\n", "stats")

    def _add(self, role: str, text: str, **extra) -> dict:
        now = datetime.now()
        entry = {"role": role, "text": text, "time": now.strftime("%H:%M"),
                 "date": now.strftime("%Y-%m-%d"), **extra}
        first = not self.transcript
        self.transcript.append(entry)
        if first:
            self._render_all()
        else:
            with self._edit():
                self._draw_entry(entry)
            self.chat.see("end")
        return entry

    def _note(self, text: str, role: str = "note", *, transient=False) -> None:
        if self._streaming:
            self._notices.append((text, role, transient))
        else:
            self._add(role, text, transient=transient)

    # ---------------- estado ----------------
    def _set_state(self, state: str) -> None:
        if state != self.state:
            self._t_state = time.perf_counter()
        self.state = state
        label, color = STATUS[state]
        self.status_label.configure(text=label)
        self.status_dot.itemconfigure(self._dot, fill=self.c[color])
        responding = state == "respondendo"
        self.send_btn.configure(text="Parar" if responding else "Enviar")
        can_send = responding or self.pending is None
        self.send_btn.configure(state="normal" if can_send else "disabled")
        idle = self._idle()
        self.new_btn.configure(state="normal" if idle else "disabled")
        self.import_btn.configure(state="normal" if idle else "disabled")
        if state != "organizando":
            self.metrics["Manutenção"] = "ociosa"
        power.keep_awake(state in BUSY)
        self._update_actions()
        self.queue_label.configure(
            text="Na fila · " + " ".join(self.pending.split())[:50] if self.pending else "")
        self._sync_extra_actions()

    def _update_actions(self) -> None:
        has_reply = any(e["role"] == "maddie" for e in self.transcript)
        can_regen = self.state == "disponivel" and bool(self.transcript) and \
            self.transcript[-1]["role"] == "maddie" and len(self.session.memory) > 0
        self.regen_btn.configure(state="normal" if can_regen else "disabled")
        self.copy_btn.configure(state="normal" if has_reply else "disabled")

    def _on_key_release(self, event=None) -> None:
        self._last_activity = time.perf_counter()
        self._autosize_entry()

    def _tick(self) -> None:
        if self.closing:
            return
        now = time.monotonic()
        if now - self._last_tick > 25 and self._idle():
            self._start_prepare()
        self._last_tick = now
        diagnostic = self._dialogs.get("diagnostics")
        if (diagnostic and diagnostic.winfo_exists() and diagnostic.winfo_viewable()
                and self.state not in BUSY and now - self._last_probe > 8):
            self._last_probe = now
            self._io.submit(self._probe_model)
        idle_s = time.perf_counter() - self._last_activity
        compact = 0 < self.cfg.idle_compact_s <= idle_s
        if (self.state == "disponivel" and self.pending is None and idle_s >= IDLE_WORK_S
                and not self.voice and not self._pressure
                and not self.entry.get("1.0", "end").strip()  # rascunho na caixa: o usuário volta já
                and self.session.has_idle_work(compact=compact)):
            self._maintenance.clear()
            self.metrics["Manutenção"] = "em curso"
            self._set_state("organizando")
            threading.Thread(target=self._maintain_worker, args=(True, compact), daemon=True).start()
        if self.state in BUSY:
            secs = int(time.perf_counter() - self._t_state)
            label = STATUS[self.state][0]
            self.status_label.configure(text=f"{label} · {secs} s" if secs >= 2 else label)
        self.root.after(TICK_MS, self._tick)

    def _draw_mem_bar(self) -> None:
        m = self.session.memory
        frac = min(1.0, m.tokens() / m.max_tokens) if m.max_tokens else 0.0
        w, h = self.mem_bar.winfo_width(), self.mem_bar.winfo_height()
        self.mem_bar.delete("all")
        if frac > 0:
            color = self.c["warn"] if frac > 0.85 else self.c["accent"]
            self.mem_bar.create_rectangle(0, 0, max(2, int(w * frac)), h, fill=color, outline="")

    def _update_side(self) -> None:
        cfg, m = self.cfg, self.session.memory
        self.model_label.configure(text=f"{cfg.model}\njanela de {cfg.num_ctx} tokens")
        pct = min(100, round(100 * m.tokens() / m.max_tokens)) if m.max_tokens else 0
        n = len(m)
        lines = [f"{n} {'troca' if n == 1 else 'trocas'} · {pct}% ocupada"]
        if m.dropped:
            kind = "resumida" if m.summary else "esquecida"
            plural = "" if m.dropped == 1 else "s"
            lines.append(f"{m.dropped} troca{plural} antiga{plural} {kind}{plural}")
        self.memory_label.configure(text="\n".join(lines))
        self._draw_mem_bar()
        current = cfg.profile_name()
        for name, b in self.profile_btns.items():
            active = name == current
            b._bg = self.c["accent_dark"] if active else self.c["panel2"]
            b.configure(bg=b._bg, fg="#ffffff" if active else self.c["fg"])
        self.profile_hint.configure(
            text=f"temperatura {num(cfg.temperature, 2)} · top-p {num(cfg.top_p, 2)}"
                 + ("" if current != "Personalizado" else " (personalizado)"))
        k = len(self.session.store.facts) if cfg.base_memory_enabled else 0
        self.base_btn.configure(
            text=f"Memória permanente ({k} {'fato' if k == 1 else 'fatos'})" if cfg.base_memory_enabled
            else "Memória permanente (desligada)")

    def _autosize_entry(self) -> None:
        try:
            lines = self.entry.count("1.0", "end", "displaylines")
            n = lines[0] if isinstance(lines, tuple) else int(lines or 1)
        except tk.TclError:
            n = 1
        self.entry.configure(height=max(2, min(8, n)))

    # ---------------- eventos das threads ----------------
    def _poll_events(self) -> None:
        try:
            until = time.perf_counter() + .012
            for _ in range(64):
                if self.closing or time.perf_counter() > until:
                    break
                try:
                    kind, payload = self.events.get_nowait()
                except queue.Empty:
                    break
                try:
                    self._handle_event(kind, payload)
                except Exception as exc:
                    self.metrics["Erro de interface"] = f"{kind} · {type(exc).__name__}"
                    self._note(f"Falha ao atualizar a interface ({kind}, {type(exc).__name__}).",
                               "error", transient=True)
            if not self.closing:
                self.desktop.tick_notice()
        finally:
            if not self.closing:
                self.root.after(POLL_MS, self._poll_events)

    def _handle_event(self, kind: str, payload) -> None:
        if kind in ("ready", "unavailable", "prepared_cancel"):
            self.preparing = False
            if self._finish_background():
                return
        if kind == "audio":
            self._voice_event(*payload)
        elif kind == "generation":
            self._generation_event(payload)
        elif kind == "models":
            self.installed_models = [m for m in payload if "cloud" not in m.casefold()]
        elif kind == "resources":
            self._resource_policy(*payload)
        elif kind == "probe":
            names, status = payload
            wanted = self.cfg.model if ":" in self.cfg.model else self.cfg.model + ":latest"
            self.metrics.update({"Modelo carregado": wanted if wanted in names else "fora da RAM",
                                 "Ollama": status})
        elif kind == "index":
            if self._revision == payload[0]:
                self._chat_entries = payload[1]
                self._render_chat_list()
        elif kind == "save_failed":
            if self._save_error != payload:
                self._save_error = payload
                self._note(f"Não consegui gravar a conversa ({payload}). Exporte uma cópia.", "error", transient=True)
        elif kind == "maintenance_cancel":
            self._save_chat(worker_done=True)
            self._become_ready()
        elif kind == "prepared_cancel":
            self._start_prepare()
        elif kind == "central_results":
            text = "Chegou um parecer." if payload == 1 else f"Chegaram {payload} pareceres."
            self._note(text + " Veja na Central MCP.", transient=True)
            self.desktop.notify("Meddie · Central MCP", text, event="central_open")
        elif kind == "central_open":
            self.desktop.show()
            self._open_central(results=True)
        elif kind.startswith("desktop_"):
            self.desktop.handle(kind, payload)
        elif kind == "state":
            self._set_state(payload)
        elif kind == "note":
            self._note(payload)
        elif kind == "unavailable":
            self.metrics.update({"Ollama": "indisponível", "Modelo carregado": "não confirmado"})
            self._leave_voice()
            self._set_state("indisponivel")
            if payload != self._last_error:
                self._note(payload, "error", transient=True)
                self._last_error = payload
            self._schedule_recheck()
        elif kind == "ready":
            self.metrics.update({"Ollama": "disponível", "Modelo carregado": self.cfg.model,
                                 "Já estava na RAM": "sim" if payload else "não"})
            if not self._ready_traced:
                self.metrics["Início do motor"] = f"{time.perf_counter() - self._t_open:.2f} s"
            self._last_error = None
            if not self._ready_traced:
                self._ready_traced = True
                self.session._trace("app_pronta", total_s=time.perf_counter() - self._t_open,
                                    fila=self.pending is not None)
            self._update_side()
            self._become_ready()
        elif kind == "maintained":
            self._after_maintenance(payload)
        elif kind == "extracted":
            self._after_extraction(*payload)
        elif kind == "task_error":
            self._note(f"Erro: {payload}", "error", transient=True)
            self._become_ready()

    def _become_ready(self) -> None:
        if self._finish_background():
            return
        self._set_state("disponivel")
        if self.pending is not None:
            text, self.pending = self.pending, None
            voice, self._voice_pending = self._voice_pending, False
            self._submit_text(text, voice=voice, queued_s=time.perf_counter() - self._pending_since)

    def _schedule_recheck(self) -> None:
        if self.closing or self._recheck_job is not None:
            return

        def job():
            self._recheck_job = None
            if self.state == "indisponivel":
                self._start_prepare()

        self._recheck_job = self.root.after(RECHECK_MS, job)

    # ---------------- enviar / responder ----------------
    def _on_enter(self, event):
        if event.state & 0x0001:  # Shift pressionado: nova linha
            return None
        self._send()
        return "break"

    def _send_or_stop(self) -> None:
        if self.state == "respondendo":
            self._stop()
        else:
            self._send()

    def _send(self) -> None:
        text = self.entry.get("1.0", "end").strip()
        if self._submit_text(text):
            self.entry.delete("1.0", "end")
            self._autosize_entry()

    def _begin_reply(self, user_text: str, queued_s: float = 0.0, voice=False) -> None:
        self._last_activity = time.perf_counter()
        self.turn = self.core.reserve()
        self._spoken_text = ""
        self.can_continue = False
        self.metrics["Fila"] = f"{queued_s:.3f} s"
        if self.voice:
            self.voice.begin_response(self.turn.generation_id)
        self._set_state("respondendo")
        with self._edit():
            self._insert("Meddie", "maddie_name")
            self._insert(f"   {datetime.now():%H:%M}\n", "time")
            self.chat.mark_set("reply_start", "end-1c")
            self.chat.mark_gravity("reply_start", "left")
            self._insert("escrevendo…", "maddie", "muted")
        self._streaming, self._placeholder = True, True
        self.chat.see("end")
        self._generation_worker = threading.Thread(target=self._chat_worker, name="resposta",
                                                   args=(self.turn, user_text, queued_s, voice), daemon=True)
        self._generation_worker.start()

    def _stream_chunk(self, chunk: str) -> None:
        if not self._streaming:
            return
        at_end = self.chat.yview()[1] >= 0.999
        with self._edit():
            if self._placeholder:
                self.chat.delete("reply_start", "end-1c")
                self._placeholder = False
            self._insert(chunk, "maddie")
        if at_end:  # não puxa a rolagem se o usuário subiu para reler
            self.chat.see("end")

    def _clear_stream_region(self) -> None:
        with self._edit():
            try:
                self.chat.delete("reply_start", "end-1c")
            except tk.TclError:
                pass
        self._streaming = self._placeholder = False

    def _finish_reply(self, info, stopped: bool) -> None:
        cfg = self.cfg
        text = info.reply
        at_end = self.chat.yview()[1] >= 0.98
        self._clear_stream_region()
        if not text.strip():
            # Nada foi escrito: tira o cabeçalho "Meddie" que ficou sozinho.
            with self._edit():
                self.chat.delete("reply_start -1 lines linestart", "end-1c")
            self._note("Resposta interrompida antes de começar." if stopped
                       else "A Meddie não escreveu nada. Tente de novo.")
        else:
            st = info.stats
            parts = []
            if info.ttft_s:
                parts.append(f"1º token {num(info.ttft_s)} s")
            if st.tokens_per_s:
                parts.append(f"{num(st.tokens_per_s)} tok/s")
            if st.output_tokens:
                parts.append(f"{st.output_tokens} tokens")
            parts.append(f"{num(info.total_s)} s")
            if stopped:
                parts.append("interrompida")
            now = datetime.now()
            entry = {"role": "maddie", "text": text, "time": now.strftime("%H:%M"),
                     "date": now.strftime("%Y-%m-%d"), "stats": " · ".join(parts)}
            self.transcript.append(entry)
            with self._edit():
                self._draw_reply_body(entry)
            self.stats_label.configure(text=" · ".join(parts))
            self.metrics.update({"Primeiro token": f"{info.ttft_s:.3f} s" if st.output_tokens else "local",
                                 "Geração": f"{st.tokens_per_s:.2f} tok/s" if st.output_tokens else "local",
                                 "Saída": f"{st.output_tokens} tokens", "Cache": str(st.cached_tokens),
                                 "Resposta": f"{info.total_s:.3f} s"})
            self.can_continue = st.done_reason == "length" and not stopped
            if self.can_continue:
                self._note("Cheguei ao limite de resposta. Use Continuar para prosseguir.", transient=True)
            if st.prompt_tokens + st.output_tokens >= cfg.num_ctx:
                self._note(f"Aviso: a janela de {cfg.num_ctx} tokens encheu; o começo da conversa pode "
                           "ter sido truncado pelo Ollama.")
        if at_end:
            self.chat.see("end")
        self._update_side()
        self._flush_notes()
        self._save_chat()
        self._last_activity = time.perf_counter()
        if self._was_offline:
            self._was_offline = False
            self._set_state("indisponivel")
            if not self._finish_background():
                self._schedule_recheck()
        else:
            self._become_ready()

    def _abort_reply(self) -> None:
        if self._streaming:
            self._clear_stream_region()
            with self._edit():
                try:
                    self.chat.delete("reply_start -1 lines linestart", "end-1c")
                except tk.TclError:
                    pass

    def _stop(self) -> None:
        if self.state == "respondendo":
            self.core.cancel()
        if self._voice_pending:
            self._cancel_pending()
        elif self.voice:
            self.voice.cancel()

    def _regenerate(self) -> None:
        if self.voice or self.state != "disponivel" or not self.transcript or self.transcript[-1]["role"] != "maddie":
            return
        user_text = self.session.pop_last()
        if user_text is None:
            return
        self.transcript.pop()
        self._render_all()
        self._begin_reply(user_text)

    # ---------------- manutenção da memória ----------------
    def _maintain_worker(self, idle: bool = False, compact: bool = False) -> None:
        try:
            rep = self.session.idle_work(cancelled=self._maintenance.is_set, compact=compact)
            self.events.put(("maintained", rep))
        except ResponseCancelled:
            self.events.put(("maintenance_cancel", None))
        except Exception as exc:
            self.events.put(("task_error", f"Falha ao organizar a memória: {exc!r}"))

    def _after_maintenance(self, rep) -> None:
        if rep.dropped:
            if rep.dropped == 1:
                what = "a troca mais antiga " + ("foi resumida" if rep.summarized else "saiu da memória")
            else:
                what = f"as {rep.dropped} trocas mais antigas " + (
                    "foram resumidas" if rep.summarized else "saíram da memória")
            self._note(f"Memória organizada: {what} ({num(rep.seconds, 0)} s).")
        self._announce_facts(rep.facts)
        if rep.error:
            self._note(f"Aviso: {rep.error}", "error")
        self._update_side()
        self._save_chat(worker_done=True)  # resumo novo e histórico menor
        self._become_ready()

    def _announce_facts(self, facts: list) -> None:
        for fact, action in facts:
            verb = "Anotei" if action == "novo" else "Atualizei"
            self._note(f"{verb} na memória permanente: {fact['fato']}")

    def extract_now(self) -> bool:
        """Chamado pelo painel de memória. False se o modelo está ocupado."""
        if self.voice or self.state != "disponivel" or not self.cfg.base_memory_enabled or not len(self.session.memory):
            return False
        self._set_state("organizando")
        threading.Thread(target=self._extract_worker, daemon=True).start()
        return True

    def _extract_worker(self) -> None:
        try:
            accepted, rejected = self.session.extract_facts(cancelled=lambda: self.closing)
            self.events.put(("extracted", (accepted, rejected)))
        except ResponseCancelled:
            pass
        except Exception as exc:
            self.events.put(("task_error", f"Falha ao extrair fatos: {exc}"))

    def _after_extraction(self, accepted: list, rejected: list) -> None:
        self._announce_facts(accepted)
        if not accepted:
            extra = f" ({len(rejected)} sugestões do modelo foram recusadas pela validação.)" if rejected else ""
            self._note("Nenhum fato novo para guardar nesta conversa." + extra)
        self._update_side()
        dlg = self._dialogs.get("memory")
        if dlg is not None and dlg.winfo_exists():
            dlg.refresh()
        self._save_chat(worker_done=True)
        self._become_ready()

    # ---------------- ações ----------------
    def _new_conversation(self) -> None:
        if not self._idle():
            return
        self.core.conversation_id = uid()
        self.can_continue = False
        self.session.clear()
        self.transcript.clear()
        self.pending = None
        self.chat_path, self.chat_created, self.chat_title, self._save_error = None, "", "", ""
        self._refresh_chat_list()
        self.stats_label.configure(text="—")
        self._render_all()
        self._update_side()
        self._update_actions()
        self._sync_extra_actions()
        if self.state == "disponivel":
            # Toda conversa nova refaz a abertura (data/hora e fatos da memória permanente).
            # Dá para digitar enquanto isso: a mensagem fica na fila.
            self._set_state("carregando")
            self._start_prepare()

    def _set_profile(self, name: str) -> None:
        self.apply_config(config_mod.replace(self.cfg, **PROFILES[name]))

    def _bump_font(self, delta: int) -> None:
        size = max(8, min(24, self.cfg.ui_font_size + delta))
        if size != self.cfg.ui_font_size:
            self.apply_config(config_mod.replace(self.cfg, ui_font_size=size))

    def apply_config(self, new: Config, save: bool = True, defer_prepare=False) -> None:
        """Aplica uma configuração nova; recarrega o modelo e refaz a janela só se for preciso."""
        if self.voice:
            self._leave_voice()
        if self.preparing or self.state in ("organizando", "respondendo"):
            self._next_cfg = (new, save)
            if self.preparing:
                self._prepare_stop.set()
                self.client.cancel()
            self._note("Ajustes serão aplicados ao liberar o motor.", transient=True)
            return
        old, self.cfg = self.cfg, new
        if save:
            try:
                config_mod.save(self.config_path, new)
            except (OSError, ConfigError) as exc:
                self._note(f"Não consegui gravar o config.json: {exc}", "error")
        self.session.set_config(new)
        need_prepare = old.load_signature() != new.load_signature()
        self._resource_policy(getattr(self, "_free", None), self._on_battery)
        if old.base_memory_enabled != new.base_memory_enabled:
            if not new.base_memory_enabled:
                self.session.pending_fact_texts.clear()
            need_prepare = self.session.refresh_system() or need_prepare
        if old.chats_dir != new.chats_dir:
            self.chat_store = chats.ChatStore(
                config_mod.project_path(self.base_dir, new.chats_dir, "chats.dir"))
            if self.chat_path is not None and not self.chat_store.is_internal(self.chat_path) \
                    and old.chats_dir and chats.ChatStore(
                        config_mod.project_path(self.base_dir, old.chats_dir, "chats.dir")
                    ).is_internal(self.chat_path):
                self.chat_path = None  # a conversa aberta era da pasta antiga: grava uma nova na pasta nova
        if new.chats_save and not old.chats_save and self.state in ("disponivel", "indisponivel"):
            self._save_chat()
        if (old.ui_theme, old.ui_font_size, old.ui_show_stats) != (new.ui_theme, new.ui_font_size,
                                                                    new.ui_show_stats):
            self.rebuild()
        elif old.chats_save != new.chats_save or old.chats_dir != new.chats_dir:
            self._render_all()
            self._refresh_chat_list()
        self._update_side()
        if need_prepare and not defer_prepare:
            self._start_prepare()

    def _last_reply_text(self) -> str:
        return next((e["text"] for e in reversed(self.transcript) if e["role"] == "maddie"), "")

    def _copy(self, text: str) -> None:
        if text:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)

    def _copy_last(self) -> None:
        self._copy(self._last_reply_text())

    def _copy_selection(self) -> None:
        try:
            self._copy(self.chat.get("sel.first", "sel.last"))
        except tk.TclError:
            pass

    def _export(self) -> None:
        msgs = [e for e in self.transcript if e["role"] in ("user", "maddie")]
        if not msgs:
            messagebox.showinfo("Exportar conversa", "Ainda não há conversa para exportar.", parent=self.root)
            return
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Exportar conversa", defaultextension=".md",
            initialfile=f"conversa_meddie_{datetime.now():%Y%m%d_%H%M}.md",
            filetypes=[("Markdown", "*.md"), ("Texto", "*.txt"),
                       ("Conversa da Meddie (reabre com contexto)", "*.json")])
        if not path:
            return
        if path.lower().endswith(".json"):
            if not self._idle():
                messagebox.showinfo("Exportar conversa", "Aguarde a Meddie terminar e tente de novo.",
                                    parent=self.root)
                return
            try:
                chats.write_document(path, self._chat_document())
            except OSError as exc:
                messagebox.showerror("Exportar conversa", f"Não consegui gravar o arquivo:\n{exc}",
                                     parent=self.root)
                return
            self._note(f"Conversa exportada para {path} (cópia; a conversa continua gravando no arquivo atual).")
            return
        lines = [f"# Conversa com a Meddie — {datetime.now():%d/%m/%Y %H:%M}", "",
                 f"Modelo: `{self.cfg.model}`", ""]
        for e in msgs:
            who = "Você" if e["role"] == "user" else "Meddie"
            lines += [f"**{who}** ({e.get('time', '')})", "", e["text"].rstrip(), ""]
        try:
            Path(path).write_text("\n".join(lines), encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Exportar conversa", f"Não consegui gravar o arquivo:\n{exc}", parent=self.root)
            return
        self._note(f"Conversa exportada para {path}")

    def _open_settings(self) -> None:
        from .dialogs import SettingsDialog
        self._open_dialog("settings", SettingsDialog)

    def _open_memory(self) -> None:
        from .dialogs import MemoryDialog
        self._open_dialog("memory", MemoryDialog)

    def _open_central(self, results: bool = False) -> None:
        from .central_ui import CentralDialog
        self._open_dialog("central", CentralDialog)
        if results:
            dialog = self._dialogs["central"]
            dialog.tabs.select(dialog.results_tab)
            dialog._refresh()

    def _watch_central(self) -> None:
        store = CentralStore(self.base_dir / "central.sqlite3")
        try:
            previous = store.count_results() if store.path.exists() else 0
        except sqlite3.Error:
            previous = None
        while not self._central_stop.wait(3):
            if not store.path.exists():
                continue
            try:
                current = store.count_results()
            except sqlite3.Error:
                continue
            if previous is not None and current > previous:
                self.events.put(("central_results", current - previous))
            previous = current

    def _open_dialog(self, key: str, cls) -> None:
        dlg = self._dialogs.get(key)
        if dlg is not None and dlg.winfo_exists():
            dlg.lift()
            dlg.focus_set()
            return
        self._dialogs[key] = cls(self)

    def _on_minimize(self, event):
        if event.widget is self.root and self.voice and not self.closing:
            self._leave_voice()

    def _on_close(self) -> None:
        if self.closing:
            return
        self.closing = True
        self._leave_voice()
        self._maintenance.set()
        self._prepare_stop.set()
        self._central_stop.set()
        self.desktop.stop()
        self.core.cancel()
        if self.turn and self._generation_worker:
            self._generation_worker.join(timeout=.6)
            while self.turn:
                try:
                    kind, event = self.events.get_nowait()
                except queue.Empty:
                    break
                if kind == "generation":
                    self._generation_event(event)
        self._io.shutdown(wait=True)
        while not self.events.empty():
            kind, payload = self.events.get_nowait()
            if kind == "save_failed":
                messagebox.showwarning("Histórico", "A gravação do histórico falhou. "
                                       "Confira o espaço e as permissões da pasta.", parent=self.root)
                break
        try:  # guarda o tamanho da janela, se mudou
            w = int(round(self.root.winfo_width() / self.scale))
            h = int(round(self.root.winfo_height() / self.scale))
            if self.root.state() == "normal" and (abs(w - self.cfg.ui_width) > 8 or abs(h - self.cfg.ui_height) > 8):
                config_mod.save(self.config_path, config_mod.replace(self.cfg, ui_width=max(640, w),
                                                                     ui_height=max(480, h)))
        except (tk.TclError, OSError, ConfigError):
            pass
        if self.cfg.unload_model_on_exit:
            self.client.unload_model(timeout=3.0)
        power.keep_awake(False)
        # A janela é dona do interpretador Tk e de todos os seus agendamentos.
        for timer in self.root.tk.call("after", "info"):
            try:
                # O widget que registrou o callback ainda precisa liberar seu próprio
                # comando Tcl no destroy. Cancele apenas o agendamento aqui.
                self.root.tk.call("after", "cancel", timer)
            except tk.TclError:
                pass
        self.root.destroy()

    # ---------------- conversas salvas (v0.4) ----------------
    def _chat_document(self) -> dict:
        first = next((e["text"] for e in self.transcript if e["role"] == "user"), "Conversa")
        title = self.chat_title or chats.make_title(first)
        created = self.chat_created or chats.now_iso()
        # Avisos marcados como 'transient' (ex.: "conversa reaberta") só valem nesta sessão.
        return chats.make_document(title, created, self.cfg.model, self.session.export_state(),
                                   [dict(e) for e in self.transcript if not e.get("transient")])

    def _save_chat(self, worker_done: bool = False) -> None:
        """Grava a conversa aberta. Chamar só da thread da interface, com a memória parada.

        `worker_done`: quem chama sabe que a thread de preparo/manutenção já terminou
        (o estado da janela ainda diz "organizando" nesse momento).
        """
        if not self.cfg.chats_save or not any(e["role"] == "user" for e in self.transcript):
            return
        if self.state in ("carregando", "organizando") and not worker_done:
            return  # uma thread pode estar mexendo na memória; a próxima gravação pega tudo
        new_file = self.chat_path is None
        if new_file:
            # Nome exclusivo mesmo com a primeira gravação ainda na fila.
            path = self.chat_store.new_path()
            self.chat_path = path.with_stem(f"{path.stem}_{self.core.conversation_id[:8]}")
            self.chat_created = chats.now_iso()
        doc = self._chat_document()
        self.chat_title = doc["titulo"]
        self._io.submit(self._write_document, self.chat_path, doc)
        if new_file:
            self._refresh_chat_list()

    def _refresh_chat_list(self) -> None:
        self._revision += 1
        self._io.submit(self._read_index, self.chat_store, self._revision)

    @staticmethod
    def _resolved(path) -> Path | None:
        if path is None:
            return None
        try:
            return Path(path).resolve()
        except OSError:
            return Path(path)

    def _idle(self) -> bool:
        return (not self.voice and self.pending is None and self.state in ("disponivel", "indisponivel"))

    def _picked_entry(self) -> chats.ChatEntry | None:
        sel = self.chat_list.curselection()
        return self._visible_entries[sel[0]] if sel and sel[0] < len(self._visible_entries) else None

    def _on_pick_chat(self) -> None:
        entry = self._picked_entry()
        if entry is None or self._resolved(entry.path) == self._resolved(self.chat_path):
            return
        if self.preparing and self.pending is None and not self.voice:
            self._next_chat = entry.path
            self._prepare_stop.set()
            self.client.cancel()
            return
        if not self._idle():
            messagebox.showinfo("Conversas", "Conclua ou cancele o envio e volte ao texto para trocar de conversa.",
                                parent=self.root)
            self._refresh_chat_list()
            return
        self._open_chat(entry.path)

    def _open_chat(self, path: Path) -> None:
        """Abre uma conversa salva: todas as mensagens voltam à tela e o contexto ao modelo."""
        try:
            self._io.submit(lambda: None).result()
            doc = chats.read_document(path)
            self.session.load_state(doc["estado"])
        except (chats.ChatFileError, ValueError) as exc:
            messagebox.showerror("Conversas", f"Não consegui abrir a conversa:\n{exc}", parent=self.root)
            self._refresh_chat_list()
            return
        self.core.conversation_id = uid()
        self.can_continue = False
        self.transcript = [dict(m) for m in doc["mensagens"]]
        if self.transcript and self.transcript[-1]["role"] == "user":
            self._add_silent("note", "A resposta a esta última mensagem não chegou a ser concluída "
                                     "(o app fechou antes). Envie de novo se quiser.")
        self.chat_path = Path(path)
        self.chat_created = str(doc.get("criada_em", "")) or chats.now_iso()
        self.chat_title = str(doc.get("titulo", "")) or chats.make_title(
            next((m["text"] for m in self.transcript if m["role"] == "user"), "Conversa"))
        self.pending, self._save_error = None, ""
        self.stats_label.configure(text="—")
        self._render_all()
        self._update_side()
        self._refresh_chat_list()
        tokens = self.session.memory.tokens() + estimate_tokens(self.session.system_prompt)
        waiting = sum(not ex.hidden for ex in self.session.memory.deferred)
        extra = (f" As {waiting} trocas mais antigas ficaram fora da leitura e entram no resumo quando "
                 "a Meddie ficar ociosa; continuam salvas na conversa." if waiting else "")
        self._add("note", f"Conversa reaberta. A Meddie está relendo o histórico recente (cerca de {tokens} "
                          "tokens). Já dá para escrever: a mensagem entra na fila." + extra, transient=True)
        if self.state == "disponivel":
            self._set_state("carregando")
            self._start_prepare()

    def _add_silent(self, role: str, text: str) -> None:
        now = datetime.now()
        self.transcript.append({"role": role, "text": text, "time": now.strftime("%H:%M"),
                                "date": now.strftime("%Y-%m-%d")})

    def _import_chat(self) -> None:
        if not self._idle():
            return
        path = filedialog.askopenfilename(
            parent=self.root, title="Importar conversa",
            filetypes=[("Conversas da Meddie", "*.json *.md"), ("Conversa salva", "*.json"),
                       ("Conversa exportada (Markdown)", "*.md")])
        if not path:
            return
        path = Path(path)
        try:
            if path.suffix.lower() == ".md":
                messages, state, title = chats.import_markdown(path)
                target = self.chat_store.new_path()
                now = chats.now_iso()
                chats.write_document(target, chats.make_document(title, now, self.cfg.model, state, messages))
                self._open_chat(target)
                self._add("note", "O arquivo .md foi convertido numa conversa nova (o .md original não muda). "
                                  "Ele só tinha o texto visível: a conversa continua, sem as notas de hora "
                                  "antigas.", transient=True)
                return
            doc = chats.read_document(path)
            target = self.chat_store.new_path()
            chats.write_document(target, doc)
        except chats.ChatFileError as exc:
            messagebox.showerror("Importar conversa", f"Não consegui importar:\n{exc}", parent=self.root)
            return
        except OSError as exc:
            messagebox.showerror("Importar conversa", f"Não consegui gravar a conversa:\n{exc}",
                                 parent=self.root)
            return
        self._open_chat(target)
        self._note("Conversa importada para uma cópia independente.", transient=True)

    def _chat_menu_popup(self, event) -> None:
        idx = self.chat_list.nearest(event.y)
        if idx < 0 or idx >= len(self._visible_entries):
            return
        entry = self._visible_entries[idx]
        if entry is None:
            return
        m = self.chat_list_menu
        m.delete(0, "end")
        m.add_command(label="Abrir", command=lambda: self._menu_open(entry))
        m.add_command(label="Renomear…", command=lambda: self._rename_chat(entry))
        m.add_command(label="Mostrar o arquivo na pasta", command=lambda: self._reveal_chat(entry))
        m.add_separator()
        m.add_command(label="Remover da lista (o arquivo fica)" if entry.external else "Apagar conversa…",
                      command=lambda: self._delete_chat(entry))
        m.tk_popup(event.x_root, event.y_root)

    def _menu_open(self, entry: chats.ChatEntry) -> None:
        if self._resolved(entry.path) == self._resolved(self.chat_path):
            return
        if self.preparing and self.pending is None and not self.voice:
            self._next_chat = entry.path
            self._prepare_stop.set()
            self.client.cancel()
            return
        if not self._idle():
            messagebox.showinfo("Conversas", "Conclua ou cancele o envio e volte ao texto para trocar de conversa.",
                                parent=self.root)
            return
        self._open_chat(entry.path)

    def _rename_chat(self, entry: chats.ChatEntry) -> None:
        name = simpledialog.askstring("Renomear conversa", "Novo nome:", initialvalue=entry.title,
                                      parent=self.root)
        if not name or not name.strip():
            return
        name = " ".join(name.split())[:120]
        is_current = self._resolved(entry.path) == self._resolved(self.chat_path)
        try:
            if is_current:
                self.chat_title = name
                if not self._idle():
                    messagebox.showinfo("Renomear conversa", "O nome novo será gravado na próxima mensagem.",
                                        parent=self.root)
                else:
                    self._save_chat()
            else:
                self._io.submit(lambda: None).result()
                doc = chats.read_document(entry.path)
                doc["titulo"] = name
                chats.write_document(entry.path, doc)
        except (chats.ChatFileError, OSError) as exc:
            messagebox.showerror("Renomear conversa", f"Não consegui renomear:\n{exc}", parent=self.root)
        self._refresh_chat_list()

    def _reveal_chat(self, entry: chats.ChatEntry) -> None:
        try:
            open_in_file_manager(entry.path, reveal=True)
        except OSError as exc:
            messagebox.showerror("Conversas", f"Não consegui abrir a pasta da conversa:\n{exc}",
                                 parent=self.root)

    def _delete_chat(self, entry: chats.ChatEntry) -> None:
        is_current = self._resolved(entry.path) == self._resolved(self.chat_path)
        if is_current and not self._idle():
            messagebox.showinfo("Conversas", "Aguarde a Meddie terminar.", parent=self.root)
            return
        if entry.external:
            question = (f"Remover \"{entry.title}\" da lista?\n\nO arquivo original não é apagado:\n{entry.path}")
        else:
            question = f"Apagar a conversa \"{entry.title}\"?\n\nIsso apaga o arquivo e não dá para desfazer."
        if not messagebox.askyesno("Conversas", question, parent=self.root):
            return
        try:
            self._io.submit(lambda: None).result()
            self.chat_store.delete(entry.path)
        except OSError as exc:
            messagebox.showerror("Conversas", f"Não consegui apagar:\n{exc}", parent=self.root)
            return
        if is_current:
            self.chat_path = None  # não regrava o que acabou de ser apagado
            self._new_conversation()
        else:
            self._refresh_chat_list()

    # ---------------- energia (v0.4) ----------------
    def _check_power(self) -> None:
        if self.closing:
            return
        self._io.submit(self._check_resources)
        self.root.after(POWER_MS, self._check_power)

    def _show_power(self) -> None:
        if hasattr(self, "power_label"):
            self.power_label.configure(
                text="Na bateria: as respostas ficam mais lentas. Ligue na tomada." if self._on_battery else "")


def run(cfg: Config, persona: str, base_dir: str | Path) -> None:
    enable_dpi_awareness()
    root = tk.Tk()
    MaddieApp(root, cfg, persona, Path(base_dir))
    root.mainloop()
