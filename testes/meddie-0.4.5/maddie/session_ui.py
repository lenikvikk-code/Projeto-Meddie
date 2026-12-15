"""Coordena preparação, áudio e eventos sem executar inferência na thread do Tk."""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from tkinter import messagebox

from . import chats, config, power
from .core import Conversation, uid
from .ollama_client import OllamaError, OllamaUnavailable, ResponseCancelled, missing_model_hint
from .router import route


def resources():
    """Apenas amostras periódicas. O modo texto não depende de psutil."""
    try:
        import psutil
        return round(psutil.virtual_memory().available / 2**30, 2)
    except (ImportError, OSError, RuntimeError):
        return None


class SessionMixin:
    def _init_controller(self):
        self.core = Conversation(self.session)
        self.turn = self.voice = self.voice_token = None
        self.voice_prefix = ""
        self.voice_muted = self.can_continue = self.preparing = False
        self._was_offline = self._started_server = False
        self._voice_pending = False
        self._notices = []
        self._visible_entries = []
        self._io = ThreadPoolExecutor(max_workers=1, thread_name_prefix="historico")
        self._revision = 0
        self._next_cfg = self._next_chat = None
        self._maintenance = threading.Event()
        self._prepare_stop = threading.Event()
        self._pressure = False
        self._last_tick = time.monotonic()
        self._last_probe = 0.0
        self._free = None
        self.installed_models = [self.cfg.model]
        self.metrics = {"Interface": "iniciando", "Ollama": "verificando",
                        "Microfone": "desligado", "Ferramentas": "locais · MCP sob demanda",
                        "Manutenção": "ociosa"}
        self._generation_worker = None

    def _first_frame(self):
        if not self.closing:
            elapsed = time.perf_counter() - self._t_open
            self.metrics["Interface"] = f"pronta em {elapsed:.2f} s"
            self._io.submit(self.session._trace, "interface", total_s=elapsed)
            self._start_prepare()

    def _start_prepare(self):
        if self.closing or self.preparing or self.state in ("organizando", "respondendo"):
            return
        self.preparing = True
        self._prepare_stop.clear()
        self._set_state("carregando")
        self._resource_policy(self._free, self._on_battery)
        self.metrics["Ollama"] = "verificando"
        threading.Thread(target=self._prepare_worker, name="preparar", daemon=True).start()

    def _check_resources(self):
        self.events.put(("resources", (resources(), power.on_battery())))

    def _probe_model(self):
        try:
            names = [model.get("name") for model in self.client.running_models()]
            status = "disponível"
        except OllamaError:
            names, status = [], "sem conexão"
        self.events.put(("probe", (names, status)))

    def _resource_policy(self, free, battery):
        pressure = free is not None and free < 1.25
        if self._pressure != pressure:
            self._pressure = pressure
            self._io.submit(self.session._trace, "recursos", pressao=pressure, livre_gib=free)
        self.voice_view.set_quality("baixa" if pressure else self.cfg.animation_quality)
        permanent = self.cfg.keep_alive in ("-1", "-1m", "-1s")
        constrained = battery is True or free is None or free < 2
        keep = "5m" if pressure else ("30m" if permanent and constrained else self.cfg.keep_alive)
        if self.client.cfg.keep_alive != keep:
            self.client.cfg = config.replace(self.cfg, keep_alive=keep)
            self._io.submit(self.session._trace, "permanencia", bateria=battery, ram_baixa=pressure, perfil=keep)
        self.metrics["Permanência efetiva"] = keep
        self._on_battery = battery
        self._free = free
        self._show_power()

    def _prepare_worker(self):
        try:
            if not self._tray_checked:
                self._tray_checked = True
                self._io.submit(self._tray_diagnostic)
            # Não faz uma requisição de versão e outra de validação para cada mensagem.
            try:
                models = self.client.installed_models()
            except OllamaUnavailable:
                binary = shutil.which("ollama")
                if not binary or self._started_server or self.cfg.port != 11434 or self.cfg.host == "::1":
                    raise
                self._started_server = True
                subprocess.Popen([binary, "serve"], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 env=dict(os.environ, OLLAMA_HOST="127.0.0.1:11434", OLLAMA_NO_CLOUD="1"),
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                for _ in range(20):
                    if self._prepare_stop.wait(.25):
                        raise ResponseCancelled()
                    try:
                        models = self.client.installed_models()
                        break
                    except OllamaUnavailable:
                        continue
                else:
                    raise OllamaUnavailable("O servidor local não iniciou. Confira o Ollama.")
            self.events.put(("models", models))
            wanted = self.cfg.model if ":" in self.cfg.model else self.cfg.model + ":latest"
            if wanted not in models:
                raise OllamaError(missing_model_hint(self.cfg.model))
            active = any(m.get("name") == wanted and m.get("context_length") == self.cfg.num_ctx
                         for m in self.client.running_models())
            if self._prepare_stop.is_set():
                raise ResponseCancelled()
            if self.session.maintenance_due():
                report = self.session.maintain(cancelled=self._prepare_stop.is_set, extract=False)
                if report.error:
                    self.events.put(("note", report.error))
            elif self.cfg.warm_up:
                # Estar na RAM não indica se esta persona e este histórico estão no cache.
                self.session.warm_up(cancelled=self._prepare_stop.is_set)
            elif not active:
                self.client.load_model()
            self.events.put(("ready", active))
        except ResponseCancelled:
            self.events.put(("prepared_cancel", None))
        except OllamaError as exc:
            self.events.put(("unavailable", str(exc)))
        except Exception as exc:
            self.events.put(("unavailable", f"Falha ao preparar o modelo ({type(exc).__name__})."))

    def _tray_diagnostic(self):
        warning = power.tray_warning()
        if warning:
            self.events.put(("note", warning))

    def _finish_background(self):
        if self.closing:
            return True
        if self._next_chat or self._next_cfg:
            self._set_state("disponivel")
            if self._next_cfg:
                new, save = self._next_cfg
                self._next_cfg = None
                self.apply_config(new, save, defer_prepare=True)
            if self._next_chat:
                path, self._next_chat = self._next_chat, None
                self._open_chat(path)
            if not self.preparing:
                self._start_prepare()
            return True
        return False

    def _edit_pending(self):
        if self.pending is not None:
            draft = self.entry.get("1.0", "end-1c")
            self.entry.insert("1.0", self.pending + ("\n" if draft else ""))
            self._cancel_pending()
            self.entry.focus_set()
            self._autosize_entry()

    def _cancel_pending(self):
        self.pending = None
        if self._voice_pending and self.voice:
            self.voice.cancel()
        self._voice_pending = False
        self._set_state(self.state)

    def _continue_answer(self):
        if self.state == "disponivel" and self.can_continue:
            self._submit_text("Continue do ponto em que parou, sem repetir o que já respondeu.")

    def _command(self, command):
        if command == "voice_off":
            self._leave_voice()
        elif command == "voice_on":
            if not self.voice:
                self._toggle_voice()
        elif command == "stop":
            if self.pending:
                self._cancel_pending()
            else:
                self._stop()
        elif command == "status":
            self._note(f"Motor {self.state} · microfone {self.metrics['Microfone']}.", transient=True)
        elif command in ("settings", "diagnostics"):
            self._leave_voice()
            (self._advanced if command == "settings" else self._diagnostics)()
        elif command in ("hide_sidebar", "show_sidebar"):
            self._set_sidebar(command == "show_sidebar")

    def _submit_text(self, text, voice=False, queued_s=0.0):
        text = text.strip()
        if not text or self.closing:
            return False
        intent = route(text)
        if intent and intent.action != "answer":
            self._command(intent.action)
            if voice and self.voice:
                self.voice.cancel()
            return True
        if self.pending is not None or self.state == "respondendo":
            return False
        self._last_activity = time.perf_counter()
        if self.state in ("carregando", "organizando") or (self.state == "indisponivel" and not intent):
            self.pending = text
            self._voice_pending = voice
            self._pending_since = self._last_activity
            self._set_state(self.state)
            if self.state == "organizando" and self.metrics["Manutenção"] == "em curso":
                self._maintenance.set()
                self.client.cancel()
            return True
        self._was_offline = self.state == "indisponivel"
        self._add("user", text)
        self._save_chat()
        self._begin_reply(text, queued_s, voice=voice)
        return True

    def _chat_worker(self, turn, text, queued_s, voice):
        final = None
        for event in self.core.events(text, voice=voice, queued_s=queued_s, turn=turn):
            if event.kind in ("chunk", "first_sentence"):
                self.events.put(("generation", event))
            else:
                final = event
        if final:
            self.events.put(("generation", final))

    def _generation_event(self, event):
        if event.turn != self.turn:
            return
        generation = event.turn.generation_id
        kind, data = event.kind, event.data
        if kind == "chunk":
            self._stream_chunk(data)
            if self.voice and not self.core.stop_requested.is_set():
                self.voice.feed(generation, data)
                self._spoken_text += data
                self.voice_view.set_transcript(self._spoken_text)
        elif kind == "first_sentence":
            self.metrics["Primeira frase"] = f"{data:.3f} s"
            self._io.submit(self.session._trace, "frase", primeira_frase_s=data)
        else:
            self.turn = None
            if self.voice:
                if kind == "done":
                    self.voice.finish_response(generation)
                else:
                    self.voice.cancel()
            if kind in ("done", "stopped"):
                self._finish_reply(data, stopped=kind == "stopped")
            else:
                self._abort_reply()
                if kind == "partial":
                    text, error = data
                    if text.strip():
                        self._add("maddie", text, stats="incompleta")
                    self._note(f"Resposta incompleta. {error}", "error")
                elif kind == "command":
                    self._command(data)
                self._flush_notes()
                self._save_chat()
                self._set_state("indisponivel")
                if not self._finish_background():
                    self._start_prepare()

    def _flush_notes(self):
        notes, self._notices = self._notices, []
        for text, role, transient in notes:
            self._note(text, role, transient=transient)

    def _write_document(self, path, doc):
        try:
            chats.write_document(path, doc)
        except Exception as exc:
            self.events.put(("save_failed", type(exc).__name__))

    def _read_index(self, store, revision):
        try:
            rows = store.list()
        except OSError:
            rows = []
        self.events.put(("index", (revision, rows)))

    def _toggle_voice(self):
        if self.voice:
            self._leave_voice()
            return
        if not self.cfg.voice_enabled:
            self._note("Habilite a voz em Voz e desempenho.", transient=True)
            return
        if self.pending or self.state in ("organizando", "respondendo"):
            self._note("Aguarde a resposta ou cancele a mensagem antes de ativar a voz.", transient=True)
            return
        if self.state == "indisponivel":
            self._note("O motor está indisponível. Verifique o Ollama antes de ativar a voz.", transient=True)
            return
        from .voice import VoiceSession
        token = self.voice_token = uid()
        self._restore_sidebar = self._sidebar_open
        self._set_sidebar(False)
        self.voice_prefix = ""
        self.voice_muted = False
        self.voice_view.set_muted(False)
        self.voice_view.set_transcript("")
        self.voice_view.show()
        self.voice_view.set_state("iniciando")
        self.voice = VoiceSession(self.base_dir, self.cfg,
                                  lambda k, d: self.events.put(("audio", (token, k, d))))
        try:
            self.voice.start()
            self._set_state(self.state)
        except Exception as exc:
            self._leave_voice()
            self._note(f"Voz indisponível ({type(exc).__name__}). Confira os opcionais.", "error", transient=True)

    def _leave_voice(self):
        voice, self.voice = self.voice, None
        self.voice_token = None
        if voice:
            voice.stop()
            self.metrics["Microfone"] = "desligado"
            self.voice_view.hide()
            self._set_sidebar(self._restore_sidebar)
            if not self.closing:
                self._set_state(self.state)
            if self.voice_prefix and not self.closing:
                self.entry.insert("end", self.voice_prefix)
            self.voice_prefix = ""
            if self._voice_pending and not self.closing:
                self._edit_pending()

    def _mute_voice(self):
        if self.voice:
            self.voice_muted = not self.voice_muted
            self.voice.mute(self.voice_muted)
            self.voice_view.set_muted(self.voice_muted)

    def _finish_voice(self):
        if self.voice:
            self.voice.finish_turn()

    def _voice_event(self, token, kind, data):
        if token != self.voice_token or not self.voice:
            return
        if kind == "voice_state":
            self.metrics["Microfone"] = data if data in ("ouvindo", "captando") else "fechado"
            self.metrics["Voz"] = data
            self.voice_view.set_state(data)
            if data == "repouso":
                self._leave_voice()
        elif kind == "voice_metrics":
            fields = {"captura_s": "Captura", "transcricao_s": "Transcrição",
                      "fala_ate_audio_s": "Fim da fala até áudio", "primeiro_audio_s": "Primeiro áudio",
                      "reproducao_s": "Reprodução"}
            safe = {k: v for k, v in data.items() if k in fields and isinstance(v, (int, float))}
            self.metrics.update({fields[k]: f"{v:.3f} s" for k, v in safe.items()})
            self._io.submit(self.session._trace, "voz", **safe)
        elif kind == "voice_error":
            self.voice_view.set_state("erro")
            self._leave_voice()
            self._note(data, "error", transient=True)
        elif kind in ("voice_limit", "voice_text"):
            text = (self.voice_prefix + " " + data).strip()
            self.voice_prefix = ""
            self.voice_view.set_transcript(text)
            if kind == "voice_limit" and messagebox.askyesno(
                    "Fala longa", "Guardei este trecho. Quer continuar falando antes de enviar?",
                    parent=self.root):
                if self.voice:
                    self.voice_prefix = text
                    self.voice.cancel()
                return
            if not self._submit_text(text, voice=True):
                self._leave_voice()
                self.entry.insert("end", text)
                self._note("Sua fala ficou no campo de texto para revisão.", transient=True)

