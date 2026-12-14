"""Preferências experimentais e diagnóstico local, sem rede nem texto de conversas."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from . import config
from .core import LIMITS
from .dialogs import AUTO, KEEP_ALIVE, _Dialog, _SettingsForm, history_budget_for


SPEAKERS = {"maria": "Maria · Windows", "helena": "Helena · Piper", "dora": "Dora · Kokoro"}
ANSWERS = {"rápida": "Conversa rápida · 96", "natural": "Conversa natural · 192",
           "explicação": "Explicação · 512", "análise": "Análise extensa · 1.024",
           "livre": "Livre · limite de Ajustes"}
STATES = {"disponivel": "Disponível", "indisponivel": "Indisponível",
          "carregando": "Carregando", "respondendo": "Respondendo", "organizando": "Organizando"}


def _options(cfg):
    """Um único mapeamento para a abertura e a restauração dos controles."""
    return {
        "voice_enabled": cfg.voice_enabled,
        "voice_progressive": cfg.voice_progressive,
        "voice_long": cfg.voice_long,
        "voice_stt": cfg.voice_stt,
        "voice_tts": SPEAKERS[cfg.voice_tts],
        "voice_threads": str(cfg.voice_threads),
        "voice_threshold": cfg.voice_threshold,
        "voice_silence_ms": str(cfg.voice_silence_ms),
        "voice_post_ms": str(cfg.voice_post_ms),
        "answer_profile": ANSWERS[cfg.answer_profile],
        "animation_quality": cfg.animation_quality,
        "num_thread": str(cfg.num_thread) if cfg.num_thread else AUTO,
        "keep_alive": dict((v, k) for k, v in KEEP_ALIVE).get(cfg.keep_alive, cfg.keep_alive),
        "traces_enabled": cfg.traces_enabled,
        "ui_show_stats": cfg.ui_show_stats,
    }


def _configured(old, values):
    fields = dict(values)
    for key, choices in (("answer_profile", ANSWERS), ("voice_tts", SPEAKERS)):
        fields[key] = {label: name for name, label in choices.items()}[fields[key]]
    fields["keep_alive"] = dict(KEEP_ALIVE).get(fields["keep_alive"], fields["keep_alive"])
    fields["num_thread"] = None if fields["num_thread"] == AUTO else int(fields["num_thread"])
    for key in ("voice_silence_ms", "voice_post_ms", "voice_threads"):
        fields[key] = int(fields[key])
    limit = LIMITS.get(fields["answer_profile"], old.num_predict)
    if limit != old.num_predict:
        fields["num_predict"] = limit
        # Não amplie uma janela de histórico deliberadamente reduzida pelo usuário.
        fields["memory_max_tokens"] = min(old.memory_max_tokens, history_budget_for(old.num_ctx, limit))
    return config.replace(old, **fields)


class AdvancedDialog(_SettingsForm):
    def __init__(self, app):
        super().__init__(app, "Meddie · Ajustes avançados")
        v = _options(app.cfg)
        self._head("Voz local")
        self._check("voice_enabled", "Habilitar o modo voz", v["voice_enabled"])
        self._hint("O microfone só é aberto ao entrar no modo voz.")
        self._combo("voice_stt", "Reconhecimento · Whisper", ["tiny", "base", "small"], v["voice_stt"])
        self._combo("voice_tts", "Voz da Meddie", list(SPEAKERS.values()), v["voice_tts"],
                    "Escolha modelos instalados neste computador. Não há download automático.")
        self._check("voice_progressive", "Falar por frases enquanto a resposta é gerada",
                    v["voice_progressive"])
        self._check("voice_long", "Fala longa · permitir pausas maiores", v["voice_long"])
        self._scale("voice_threshold", "Limiar de detecção da fala", .05, .95, v["voice_threshold"])
        self._hint("Diminua para captar falas baixas. Aumente se houver disparos por ruído.")
        self._combo("voice_silence_ms", "Silêncio para concluir (ms)",
                    ["500", "800", "1000", "1200", "1600", "2000", "3000", "5000"], v["voice_silence_ms"])
        self._combo("voice_post_ms", "Pausa após reprodução (ms)",
                    ["0", "100", "250", "400", "600", "1000", "1500"], v["voice_post_ms"])
        self._combo("voice_threads", "Threads de voz", ["1", "2", "3", "4", "6", "8"], v["voice_threads"])

        self._head("Resposta e desempenho")
        self._combo("answer_profile", "Perfil de resposta · tokens", list(ANSWERS.values()), v["answer_profile"],
                    "Livre usa o limite manual de Ajustes. Os demais perfis permitem pedidos de detalhe.")
        self._combo("num_thread", "Threads do Ollama", [AUTO, "2", "4", "6", "8", "12"], v["num_thread"],
                    "Mudar a quantidade de threads recarrega o modelo.")
        self._keep_alive(app.cfg)
        self._combo("animation_quality", "Qualidade da animação", ["baixa", "normal", "alta"],
                    v["animation_quality"])

        self._head("Métricas")
        self._check("traces_enabled", "Gravar métricas locais sem o texto das mensagens", v["traces_enabled"])
        self._check("ui_show_stats", "Mostrar tempos abaixo das respostas", v["ui_show_stats"])
        tk.Frame(self.body, bg=self.c["bg"], height=app.px(14)).grid(row=self._row, column=0)
        self.grab_set()

    def _save(self):
        try:
            cfg = _configured(self.app.cfg, {k: var.get() for k, var in self.v.items()})
        except (config.ConfigError, ValueError, tk.TclError) as exc:
            messagebox.showerror("Ajustes avançados", str(exc), parent=self)
            return
        self.destroy()
        if cfg != self.app.cfg:
            self.app.apply_config(cfg)

    def _defaults(self):
        # Os padrões da 0.4.5 diferem da leitura de configurações sem o bloco de experimentos.
        defaults = config.replace(config.Config(), answer_profile="natural", num_predict=LIMITS["natural"], ui_show_stats=False)
        for key, value in _options(defaults).items():
            var = self.v[key]
            var.set(value)
            if key == "voice_threshold":
                var._shown.configure(text=f"{value:.2f}")


class DiagnosticsDialog(_Dialog):
    """Somente observação. O estado da RAM é consultado em segundo plano. Não inicia captura."""
    def __init__(self, app):
        super().__init__(app, "Meddie · Diagnóstico", 660, 640)
        self._job = None
        self._ps = None
        try:
            import psutil
            psutil.cpu_percent(interval=None)  # primeira leitura não representa um intervalo
            self._ps = psutil
        except (ImportError, OSError, RuntimeError):
            pass
        px = app.px
        self.label(self, "Diagnóstico local", bold=True).pack(anchor="w", padx=px(16), pady=(px(16), px(3)))
        self.label(self, "Atualizado a cada segundo enquanto este painel estiver aberto.",
                   muted=True).pack(anchor="w", padx=px(16), pady=(0, px(12)))
        app.button(self, "Fechar", self.destroy).pack(side="bottom", anchor="e", padx=px(16), pady=px(12))
        body = tk.Frame(self, bg=self.c["bg"])
        body.pack(fill="both", expand=True, padx=px(16))
        scroll = ttk.Scrollbar(body, orient="vertical")
        self.table = ttk.Treeview(body, columns=("name", "value"), show="headings", selectmode="browse",
                                  yscrollcommand=scroll.set)
        scroll.configure(command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)
        self.table.heading("name", text="Indicador", anchor="w")
        self.table.heading("value", text="Estado ou última medição", anchor="w")
        self.table.column("name", width=px(245), minwidth=px(160))
        self.table.column("value", width=px(340), minwidth=px(190))
        self.table.tag_configure("stripe", background=self.c["panel"])
        self._update_rows(first=True)

    def _system(self, first):
        cpu = ram = "Indisponível"
        if self._ps:
            try:
                cpu = "Medindo…" if first else f"{self._ps.cpu_percent(interval=None):.1f}%"
                mem = self._ps.virtual_memory()
                ram = f"{mem.percent:.1f}% · {mem.available / 2**30:.1f} GiB disponíveis"
            except (OSError, RuntimeError, self._ps.Error):
                pass
        return {"CPU do sistema": cpu, "RAM do sistema": ram}

    def _update_rows(self, first=False):
        self._job = None
        if first or self.winfo_viewable():
            app = self.app
            cfg, memory, voice = app.cfg, app.session.memory, app.voice_view
            rows = {
                "Modelo carregado": "Aguardando confirmação",
                "Modelo configurado": cfg.model,
                "Estado da Meddie": STATES.get(app.state, app.state),
                "Microfone": voice.microphone,
                "Modelo de transcrição": f"Whisper {cfg.voice_stt}",
                "Voz selecionada": SPEAKERS[cfg.voice_tts],
                "Animação": f"{voice.fps:.1f} FPS" if voice.fps else "—",
                "Contexto do modelo": f"{cfg.num_ctx} tokens",
                "Histórico estimado": f"{memory.tokens()} de {memory.max_tokens} tokens",
                "Limite do perfil": f"{cfg.num_predict} tokens" if cfg.num_predict > 0 else "Janela disponível",
                "Threads do Ollama": str(cfg.num_thread or AUTO),
                "Métricas em disco": "Ativas" if cfg.traces_enabled else "Desativadas",
                **self._system(first),
                **dict.fromkeys(("Início do motor", "Transcrição", "Fila", "Primeiro token",
                                 "Primeira frase", "Primeiro áudio", "Geração", "Saída"), "—"),
                **app.metrics,
            }
            for i, (name, value) in enumerate(rows.items()):
                if self.table.exists(name):
                    self.table.set(name, "value", str(value))
                else:
                    self.table.insert("", "end", iid=name, values=(name, str(value)),
                                      tags=("stripe",) if i % 2 else ())
            for key in self.table.get_children():
                if key not in rows:
                    self.table.delete(key)
        self._job = self.after(1000, self._update_rows)

    def destroy(self):
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None
        super().destroy()


class AdvancedMixin:
    def _advanced(self):
        if self.voice_view.active:
            self._leave_voice()
        self._open_dialog("advanced", AdvancedDialog)

    def _diagnostics(self):
        self._open_dialog("diagnostics", DiagnosticsDialog)
