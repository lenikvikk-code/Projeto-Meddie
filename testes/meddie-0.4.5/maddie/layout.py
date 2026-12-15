"""Composição da janela de chat. Os eventos e o estado pertencem à aplicação."""
from __future__ import annotations

import sys
import tkinter as tk
import unicodedata
from datetime import date, timedelta
from tkinter import ttk

from . import __version__
from .config import PROFILES
from .eyes import VoiceView

FAMILY = "DejaVu Sans" if sys.platform.startswith("linux") else "Segoe UI"
MONO = "DejaVu Sans Mono" if sys.platform.startswith("linux") else "Consolas"
THEMES = {
    "escuro": dict(bg="#0C1018", panel="#141923", panel2="#1B202C", border="#2A3040",
                   fg="#E8EAF0", muted="#A2A9BA", accent="#DC143C", accent_dark="#A71132",
                   accent_fg="#FFFFFF", bright="#FF5369", error="#FF8190", ok="#64D4AD",
                   warn="#E5BB6E", code_bg="#222939", entry_bg="#181F2B", user="#B6C6E0"),
    "claro": dict(bg="#FAFBFD", panel="#EEF1F6", panel2="#E0E5EF", border="#C8D0DF",
                  fg="#1B2130", muted="#56627A", accent="#C01033", accent_dark="#970D2B",
                  accent_fg="#FFFFFF", bright="#BC0D35", error="#B32036", ok="#15734F",
                  warn="#885800", code_bg="#E7EAF3", entry_bg="#FFFFFF", user="#495F80"),
}


def _key(text):
    """Busca por título tolerante a acentos e capitalização."""
    return "".join(ch for ch in unicodedata.normalize("NFD", text.casefold())
                   if not unicodedata.combining(ch))


def _grouped(entries, search, today):
    query = _key(search.strip())
    groups = {}
    for entry in entries:
        if query and query not in _key(entry.title):
            continue
        try:
            day = date.fromisoformat(entry.updated[:10])
        except (TypeError, ValueError):
            day = None
        groups.setdefault(day, []).append(entry)
    labels = {today: "Hoje", today - timedelta(days=1): "Ontem", None: "Sem data"}
    for day in sorted(groups, key=lambda d: d or date.min, reverse=True):
        label = labels[day] if day in labels else day.strftime("%d/%m/%Y")
        yield label, groups[day]


def _mark(parent, px, bg, color):
    """Duas hastes inclinadas e um recorte central formam o M da Meddie."""
    size = px(29)
    mark = tk.Canvas(parent, width=size, height=size, highlightthickness=0, bg=bg)
    for coords in ((1, 24, 5, 5, 9, 5, 15, 16, 12, 21, 8, 13, 6, 24),
                   (14, 11, 19, 5, 23, 5, 28, 24, 23, 24, 20, 13, 16, 17)):
        mark.create_polygon(*[px(n) for n in coords], fill=color, outline="")
    return mark


def set_titlebar(window, dark: bool) -> None:
    """Barra de título escura/clara no Windows 10/11 (acompanha o tema). Ignorado se não der."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        value = ctypes.c_int(1 if dark else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass


class LayoutMixin:
    def _style_ttk(self) -> None:
        c = self.c
        st = ttk.Style(self.root)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure(".", background=c["bg"], foreground=c["fg"], fieldbackground=c["entry_bg"],
                     bordercolor=c["border"], lightcolor=c["border"], darkcolor=c["border"],
                     troughcolor=c["panel2"], font=self.font(-1))
        st.configure("Vertical.TScrollbar", background=c["panel2"], troughcolor=c["bg"],
                     arrowcolor=c["muted"], bordercolor=c["bg"], relief="flat")
        st.map("Vertical.TScrollbar", background=[("active", c["border"])])
        st.configure("TCombobox", fieldbackground=c["entry_bg"], background=c["panel2"],
                     foreground=c["fg"], arrowcolor=c["fg"], selectbackground=c["entry_bg"],
                     selectforeground=c["fg"], padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", c["entry_bg"])],
               foreground=[("readonly", c["fg"])], selectbackground=[("readonly", c["entry_bg"])],
               selectforeground=[("readonly", c["fg"])])
        st.configure("TSpinbox", fieldbackground=c["entry_bg"], foreground=c["fg"], arrowcolor=c["fg"],
                     background=c["panel2"], padding=4)
        st.configure("TCombobox", lightcolor=c["panel2"], darkcolor=c["panel2"], arrowsize=self.px(12))
        st.map("TCombobox",
               background=[("pressed", c["border"]), ("active", c["border"]), ("!disabled", c["panel2"])],
               arrowcolor=[("!disabled", c["fg"])], bordercolor=[("focus", c["accent_dark"])],
               lightcolor=[("!disabled", c["panel2"])], darkcolor=[("!disabled", c["panel2"])])
        st.configure("Horizontal.TScale", background=c["accent"], troughcolor=c["panel2"],
                     bordercolor=c["panel2"], lightcolor=c["accent"], darkcolor=c["accent"])
        st.map("Horizontal.TScale", background=[("active", c["accent_dark"])])
        st.configure("TCheckbutton", background=c["bg"], foreground=c["fg"], focuscolor=c["bg"],
                     indicatorbackground=c["entry_bg"], indicatorforeground=c["accent_fg"],
                     upperbordercolor=c["border"], lowerbordercolor=c["border"], padding=2)
        st.map("TCheckbutton", background=[("active", c["bg"])], foreground=[("active", c["fg"])],
               indicatorbackground=[("selected", c["accent"]), ("active", c["panel2"])])
        st.configure("Treeview", background=c["entry_bg"], fieldbackground=c["entry_bg"],
                     foreground=c["fg"], rowheight=self.px(26), bordercolor=c["border"])
        st.configure("Treeview.Heading", background=c["panel2"], foreground=c["fg"], relief="flat",
                     font=self.font(-1, "bold"))
        st.map("Treeview", background=[("selected", c["accent_dark"])], foreground=[("selected", "#ffffff")])
        st.configure("TButton", foreground=c["fg"], background=c["panel2"], padding=(10, 6))
        st.map("TButton", background=[("active", c["border"])],
               foreground=[("disabled", c["muted"])])
        st.configure("TNotebook.Tab", padding=(12, 6), background=c["panel2"])
        st.map("TNotebook.Tab", background=[("selected", c["bg"])],
               foreground=[("selected", c["bright"])])
        self.root.option_add("*TCombobox*Listbox.background", c["entry_bg"])
        self.root.option_add("*TCombobox*Listbox.foreground", c["fg"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", c["accent_dark"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")

    def button(self, parent, text, cmd, kind="flat", **kw) -> tk.Button:
        """Botão plano no tema. kind: 'primary', 'flat' ou 'ghost'."""
        c = self.c
        bg, fg, hover = {
            "primary": (c["accent"], c["accent_fg"], c["accent_dark"]),
            "flat": (c["panel2"], c["fg"], c["border"]),
            "ghost": (parent.cget("bg"), c["muted"], c["panel2"]),
        }[kind]
        b = tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, activebackground=hover,
                      activeforeground=fg if kind != "ghost" else c["fg"], relief="flat", bd=0,
                      font=kw.pop("font", self.font(-1, "bold" if kind == "primary" else "normal")),
                      padx=kw.pop("padx", self.px(12)), pady=kw.pop("pady", self.px(6)),
                      cursor="hand2", disabledforeground=c["muted"], highlightthickness=0, **kw)
        b._bg, b._hover = bg, hover
        b.bind("<Enter>", lambda e: b.configure(bg=b._hover) if b["state"] != "disabled" else None)
        b.bind("<Leave>", lambda e: b.configure(bg=b._bg))
        return b

    def _build_ui(self) -> None:
        c, r = self.c, self.root
        r.configure(bg=c["bg"])
        set_titlebar(r, self.cfg.ui_theme == "escuro")
        self._style_ttk()
        self.body = tk.Frame(r, bg=c["bg"])
        self.body.pack(fill="both", expand=True)
        self.sidebar = tk.Frame(self.body, bg=c["panel"], width=self.px(266))
        self.sidebar.pack_propagate(False)
        self._build_sidebar(self.sidebar)
        self.main_area = tk.Frame(self.body, bg=c["bg"])
        self.main_area.pack(fill="both", expand=True)
        self._build_main(self.main_area)
        self._set_sidebar(getattr(self, "_sidebar_open", True))
        self._bind_keys()
        self._render_all()
        self._update_side()
        self._refresh_chat_list()
        self._show_power()

    def _set_sidebar(self, opened):
        self._sidebar_open = opened
        if opened:
            self.sidebar.pack(side="left", fill="y", before=self.main_area)
        else:
            self.sidebar.pack_forget()

    def _build_sidebar(self, side):
        c, px = self.c, self.px
        bg = c["panel"]
        pad = px(16)
        tk.Frame(side, bg=c["border"], width=1).pack(side="right", fill="y")
        top = tk.Frame(side, bg=bg)
        top.pack(fill="x", padx=pad, pady=(px(17), px(16)))
        _mark(top, px, bg, c["bright"]).pack(side="left")
        tk.Label(top, text="Meddie", font=(FAMILY, 17, "bold"), bg=bg,
                 fg=c["fg"]).pack(side="left", padx=px(7))
        tk.Label(top, text=__version__, font=(FAMILY, 9), bg=bg, fg=c["muted"]).pack(side="right")
        self.new_btn = self.button(side, "＋   Nova conversa", self._new_conversation, "primary",
                                   anchor="w", font=(FAMILY, 10, "bold"), pady=px(8))
        self.new_btn.pack(fill="x", padx=pad)
        search = tk.Frame(side, bg=c["panel2"], padx=px(8), pady=px(6))
        search.pack(fill="x", padx=pad, pady=(px(10), px(6)))
        tk.Label(search, text="Buscar", bg=c["panel2"], fg=c["muted"],
                 font=(FAMILY, 9)).pack(side="left")
        self._chat_query = tk.StringVar(master=side)
        self.search_entry = tk.Entry(search, textvariable=self._chat_query, bg=c["panel2"],
                                     fg=c["fg"], insertbackground=c["fg"], relief="flat", bd=0,
                                     font=(FAMILY, 10), width=5, selectbackground=c["accent_dark"])
        self.search_entry.pack(side="left", fill="x", expand=True, padx=px(7))
        self._chat_query.trace_add("write", lambda *_: self._render_chat_list())
        self.search_entry.bind("<Escape>", self._leave_search)
        tools = tk.Frame(side, bg=bg)
        tools.pack(side="bottom", fill="x", padx=px(12), pady=(px(6), px(12)))
        tk.Frame(tools, height=1, bg=c["border"]).pack(fill="x", pady=(0, px(7)))

        def action(label, handler):
            b = self.button(tools, label, handler, "ghost", font=(FAMILY, 10),
                            padx=px(7), pady=px(5), anchor="w")
            b.configure(fg=c["fg"])
            b.pack(fill="x")
            return b

        action("Central MCP", self._open_central)
        self.desktop_btn = action("Documentos", lambda: self.desktop.review_next())
        if hasattr(self, "desktop"):
            self.desktop.refresh_button()
        self.base_btn = action("Memória permanente", self._open_memory)
        self.base_btn.configure(font=(FAMILY, 9))
        action("Ajustes", self._open_settings)
        action("Voz e desempenho", self._advanced)

        # Controles de estilo e dados técnicos ficam em um painel sob demanda.
        self.preferences = tk.Frame(self.body,
                                    bg=bg, highlightthickness=1, highlightbackground=c["border"])
        self._build_preferences(self.preferences)
        head = tk.Frame(side, bg=bg)
        head.pack(fill="x", padx=pad, pady=(px(6), px(3)))
        tk.Label(head, text="Conversas", bg=bg, fg=c["fg"], font=(FAMILY, 10, "bold")).pack(side="left")
        self.import_btn = self.button(head, "Importar…", self._import_chat, "ghost",
                                      padx=px(3), pady=px(1), font=(FAMILY, 9))
        self.import_btn.pack(side="right")
        history = tk.Frame(side, bg=bg)
        history.pack(fill="both", expand=True, padx=(px(12), px(6)))
        self.chat_list = tk.Listbox(history, bg=bg, fg=c["fg"], selectbackground=c["accent_dark"],
                                    selectforeground="#FFFFFF", font=(FAMILY, 10), activestyle="none",
                                    highlightthickness=0, borderwidth=0, relief="flat", selectborderwidth=px(3),
                                    exportselection=False, width=1, height=1)
        scroll = ttk.Scrollbar(history, orient="vertical", command=self.chat_list.yview)
        self.chat_list.configure(yscrollcommand=lambda a, b: self._scroll_if_needed(scroll, a, b))
        scroll.pack(side="right", fill="y")
        self.chat_list.pack(side="left", fill="both", expand=True)
        self.chat_list.bind("<<ListboxSelect>>", lambda e: self._on_pick_chat())
        self.chat_list.bind("<Button-3>", self._chat_menu_popup)
        self.chat_list_menu = tk.Menu(self.chat_list, tearoff=0)
        self._visible_entries = []

    @staticmethod
    def _scroll_if_needed(scroll, first, last):
        if float(first) <= 0 and float(last) >= 1:
            scroll.pack_forget()
        elif not scroll.winfo_manager():
            scroll.pack(side="right", fill="y", before=scroll.master.winfo_children()[0])

    def _leave_search(self, _event):
        self._chat_query.set("")
        self.entry.focus_set()
        return "break"

    def _render_chat_list(self):
        lb = self.chat_list
        current = self._resolved(self.chat_path)
        lb.delete(0, "end")
        self._visible_entries = []
        selected = None
        for label, group in _grouped(self._chat_entries, self._chat_query.get(), date.today()):
            lb.insert("end", "  " + label)
            lb.itemconfig("end", fg=self.c["muted"], selectforeground=self.c["muted"],
                          selectbackground=self.c["panel"])
            self._visible_entries.append(None)
            for entry in group:
                if current and self._resolved(entry.path) == current:
                    selected = len(self._visible_entries)
                lb.insert("end", ("  ↗  " if entry.external else "  ") + entry.title)
                self._visible_entries.append(entry)
        if selected is not None:
            lb.selection_set(selected)
            lb.see(selected)
        if not self._visible_entries:
            lb.insert("end", "  Nenhum resultado" if self._chat_query.get().strip() else "  Sem conversas salvas")
            lb.itemconfig("end", fg=self.c["muted"], selectforeground=self.c["muted"],
                          selectbackground=self.c["panel"])
            self._visible_entries.append(None)

    def _build_preferences(self, parent):
        c, px = self.c, self.px
        bg = c["panel"]
        pad = px(16)

        def line(text, **kwargs):
            label = tk.Label(parent, text=text, bg=bg, fg=c["muted"], font=(FAMILY, 9),
                             anchor="w", justify="left", wraplength=px(265), **kwargs)
            label.pack(fill="x", padx=pad, pady=px(3))
            return label

        heading = tk.Frame(parent, bg=bg)
        heading.pack(fill="x", padx=pad, pady=(px(10), 0))
        tk.Label(heading, text="Estilo da resposta", bg=bg, fg=c["fg"],
                 font=(FAMILY, 10, "bold")).pack(side="left")
        self.button(heading, "Fechar", parent.place_forget, "ghost", padx=px(3),
                    pady=px(2), font=(FAMILY, 9)).pack(side="right")
        prof = tk.Frame(parent, bg=bg)
        prof.pack(fill="x", padx=pad, pady=(px(8), 0))
        self.profile_btns = {}
        for i, name in enumerate(PROFILES):
            btn = self.button(prof, name, lambda n=name: self._set_profile(n),
                              padx=px(3), pady=px(6), font=(FAMILY, 9))
            btn.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else px(4), 0))
            prof.grid_columnconfigure(i, weight=1, uniform="p")
            self.profile_btns[name] = btn
        self.profile_hint = line("")
        tk.Frame(parent, bg=c["border"], height=1).pack(fill="x", padx=pad, pady=px(7))
        self.model_label = line("")
        self.mem_bar = tk.Canvas(parent, height=px(5), bg=c["panel2"], highlightthickness=0, width=px(260))
        self.mem_bar.pack(fill="x", padx=pad, pady=(px(6), px(2)))
        self.mem_bar.bind("<Configure>", lambda e: self._draw_mem_bar())
        self.memory_label = line("")
        self.stats_label = line("")
        self.button(parent, "Diagnóstico", self._diagnostics, "flat", font=(FAMILY, 9)).pack(
            fill="x", padx=pad, pady=(px(6), pad))

    def _toggle_preferences(self):
        if self.preferences.winfo_manager():
            self.preferences.place_forget()
        else:
            self.preferences.place(relx=1, x=-self.px(16), y=self.px(52), anchor="ne",
                                   width=self.px(306))
            self.preferences.lift()


    def _build_main(self, main):
        c, px = self.c, self.px
        bg = c["bg"]
        header = tk.Frame(main, bg=bg)
        header.pack(fill="x", padx=px(14), pady=px(10))
        self.button(header, "☰", lambda: self._set_sidebar(not self._sidebar_open), "ghost",
                    padx=px(7), pady=px(3), font=(FAMILY, 13)).pack(side="left")
        tk.Frame(header, width=1, height=px(18), bg=c["border"]).pack(side="left", padx=px(10))
        self.status_dot = tk.Canvas(header, width=px(12), height=px(14), bg=bg, highlightthickness=0)
        self.status_dot.pack(side="left")
        self._dot = self.status_dot.create_oval(px(2), px(3), px(10), px(11), fill=c["muted"], outline="")
        self.status_label = tk.Label(header, bg=bg, fg=c["muted"], font=(FAMILY, 9))
        self.status_label.pack(side="left", padx=(px(4), 0))
        self.button(header, "Estilo  ▾", self._toggle_preferences, "flat",
                    font=(FAMILY, 9), padx=px(9), pady=px(4)).pack(side="right")
        self.button(header, "Exportar", self._export, "ghost",
                    font=(FAMILY, 9), padx=px(10), pady=px(4)).pack(side="right", padx=px(4))
        tk.Frame(main, bg=c["border"], height=1).pack(fill="x")

        # O espaço de leitura cresce até uma medida confortável em janelas largas.
        reading = tk.Frame(main, bg=bg)
        reading.pack(fill="both", expand=True)
        def resize(event):
            margin = max(px(18), (event.width - px(920)) // 2)
            if int(reading.cget("padx")) != margin:
                reading.configure(padx=margin)
        main.bind("<Configure>", resize, add="+")
        bottom = tk.Frame(reading, bg=bg)
        bottom.pack(side="bottom", fill="x", pady=(0, px(12)))
        self.hint_label = tk.Label(bottom, text="Enter envia    ·    Shift+Enter quebra a linha    ·    Esc interrompe",
                                   bg=bg, fg=c["muted"], font=(FAMILY, 8), anchor="center")
        self.hint_label.pack(side="bottom", fill="x", pady=(px(7), 0))
        self.entry_border = tk.Frame(bottom, bg=c["border"], padx=1, pady=1)
        self.entry_border.pack(side="bottom", fill="x")
        panel = tk.Frame(self.entry_border, bg=c["entry_bg"])
        panel.pack(fill="x")
        self.entry = tk.Text(panel, height=2, width=10, wrap="word", bg=c["entry_bg"], fg=c["fg"],
                             insertbackground=c["bright"], font=self.font(), relief="flat",
                             bd=0, highlightthickness=0, padx=px(14), pady=px(10), undo=True,
                             selectbackground=c["accent_dark"], selectforeground="#ffffff")
        self.entry.pack(fill="x")
        self.entry.bind("<Return>", self._on_enter)
        self.entry.bind("<KeyRelease>", self._on_key_release)
        self.entry.bind("<FocusIn>", lambda e: self.entry_border.configure(bg=c["accent_dark"]))
        self.entry.bind("<FocusOut>", lambda e: self.entry_border.configure(bg=c["border"]))
        self.entry.focus_set()
        send_row = tk.Frame(panel, bg=c["entry_bg"])
        send_row.pack(fill="x", padx=px(10), pady=(0, px(10)))
        self.send_btn = self.button(send_row, "Enviar", self._send_or_stop, "primary",
                                    width=8, font=(FAMILY, 10, "bold"))
        self.send_btn.pack(side="right")
        self.voice_btn = self.button(send_row, "Modo voz", self._toggle_voice, "flat",
                                     font=(FAMILY, 10, "bold"), padx=px(10))
        self.voice_btn.pack(side="left")
        self.power_label = tk.Label(send_row, text="", bg=c["entry_bg"], fg=c["warn"],
                                    font=(FAMILY, 8), anchor="w")
        self.power_label.pack(side="left", padx=px(10))
        self.queue_label = tk.Label(bottom, text="", bg=bg, fg=c["warn"], font=(FAMILY, 9),
                                    anchor="w", justify="left")
        self.queue_label.pack(side="bottom", fill="x")
        actions = tk.Frame(bottom, bg=bg)
        actions.pack(side="bottom", fill="x", pady=(0, px(3)))
        def quick_action(label, command, kind="ghost"):
            return self.button(actions, label, command, kind, padx=px(7), pady=px(3),
                               font=(FAMILY, 9))
        self.regen_btn = quick_action("Regenerar", self._regenerate)
        self.copy_btn = quick_action("Copiar resposta", self._copy_last)
        self.regen_btn.pack(side="left")
        self.copy_btn.pack(side="left")
        self.cancel_pending_btn = quick_action("Cancelar", self._cancel_pending)
        self.edit_pending_btn = quick_action("Editar", self._edit_pending, "flat")
        self.continue_btn = quick_action("Continuar", self._continue_answer, "flat")

        chat_frame = tk.Frame(reading, bg=bg)
        chat_frame.pack(fill="both", expand=True, pady=(px(5), px(4)))
        self.chat = tk.Text(chat_frame, wrap="word", bg=bg, fg=c["fg"], font=self.font(),
                            width=1, height=1, relief="flat", padx=px(8), pady=px(8), state="disabled",
                            selectbackground=c["accent_dark"], selectforeground="#ffffff", cursor="arrow",
                            spacing1=px(2), spacing2=px(4), spacing3=px(3), highlightthickness=0, insertwidth=0)
        scroll = ttk.Scrollbar(chat_frame, orient="vertical", command=self.chat.yview)
        self.chat.configure(yscrollcommand=lambda a, b: self._scroll_if_needed(scroll, a, b))
        scroll.pack(side="right", fill="y")
        self.chat.pack(side="left", fill="both", expand=True)
        self._configure_tags()
        self.chat_menu = tk.Menu(self.chat, tearoff=0)
        self.chat_menu.add_command(label="Copiar seleção", command=self._copy_selection)
        self.chat_menu.add_command(label="Copiar última resposta", command=self._copy_last)
        self.chat_menu.add_separator()
        self.chat_menu.add_command(label="Selecionar tudo",
                                   command=lambda: self.chat.tag_add("sel", "1.0", "end-1c"))
        self.chat.bind("<Button-3>", lambda e: self.chat_menu.tk_popup(e.x_root, e.y_root))
        self.voice_view = VoiceView(main, self)

    def _sync_extra_actions(self):
        pending = self.pending is not None
        # Em janelas pequenas, dê prioridade à edição/cancelamento da mensagem na fila.
        if pending:
            self.regen_btn.pack_forget()
            self.copy_btn.pack_forget()
        elif not self.copy_btn.winfo_manager():
            self.regen_btn.pack(side="left")
            self.copy_btn.pack(side="left")
        for btn, visible in ((self.cancel_pending_btn, pending), (self.edit_pending_btn, pending),
                             (self.continue_btn, not pending and getattr(self, "can_continue", False)
                              and self.state == "disponivel")):
            if visible and not btn.winfo_manager():
                btn.pack(side="right", padx=2)
            elif not visible and btn.winfo_manager():
                btn.pack_forget()

    def _configure_tags(self) -> None:
        c, t = self.c, self.chat
        ind = 0
        t.tag_configure("user_name", foreground=c["user"], font=self.font(0, "bold"), spacing1=self.px(18))
        t.tag_configure("maddie_name", foreground=c["bright"], font=self.font(0, "bold"),
                        spacing1=self.px(18))
        t.tag_configure("time", foreground=c["muted"], font=self.font(-3))
        t.tag_configure("user", foreground=c["fg"], lmargin1=ind, lmargin2=ind, rmargin=ind)
        t.tag_configure("maddie", foreground=c["fg"], lmargin1=ind, lmargin2=ind, rmargin=ind)
        t.tag_configure("list", lmargin1=ind + self.px(8), lmargin2=ind + self.px(30))
        t.tag_configure("list2", lmargin1=ind + self.px(30), lmargin2=ind + self.px(52))
        t.tag_configure("quote", foreground=c["muted"], lmargin1=ind + self.px(14), lmargin2=ind + self.px(14),
                        font=self.font(0, "italic"))
        t.tag_configure("heading", font=self.font(2, "bold"), spacing1=self.px(6))
        t.tag_configure("bold", font=self.font(0, "bold"))
        t.tag_configure("italic", font=self.font(0, "italic"))
        t.tag_configure("code", font=self.font(-1, family=MONO), background=c["code_bg"])
        t.tag_configure("codeblock", font=self.font(-1, family=MONO), background=c["code_bg"],
                        lmargin1=ind + self.px(8), lmargin2=ind + self.px(8), rmargin=ind)
        t.tag_configure("muted", foreground=c["muted"])
        t.tag_configure("stats", foreground=c["muted"], font=self.font(-3), lmargin1=ind, lmargin2=ind)
        t.tag_configure("note", foreground=c["muted"], font=self.font(-2), spacing1=self.px(8),
                        lmargin1=ind, lmargin2=ind)
        t.tag_configure("error", foreground=c["error"], font=self.font(-2), spacing1=self.px(8),
                        lmargin1=ind, lmargin2=ind)
        t.tag_configure("welcome", foreground=c["fg"], font=self.font(4, "bold"), justify="center",
                        spacing1=self.px(72))
        t.tag_configure("welcome2", foreground=c["muted"], font=self.font(-2), justify="center",
                        spacing1=self.px(8))
        for tag in ("bold", "italic", "code", "heading", "codeblock", "list", "list2", "quote", "sel"):
            t.tag_raise(tag)

    def _bind_keys(self) -> None:
        if getattr(self, "_keys_bound", False):
            return
        self._keys_bound = True
        r = self.root
        r.bind("<Escape>", lambda e: self._stop())
        r.bind("<Control-n>", lambda e: self._new_conversation())
        r.bind("<Control-comma>", lambda e: self._open_settings())
        r.bind("<Control-plus>", lambda e: self._bump_font(1))
        r.bind("<Control-equal>", lambda e: self._bump_font(1))
        r.bind("<Control-minus>", lambda e: self._bump_font(-1))

        r.bind("<Control-b>", lambda e: self._set_sidebar(not self._sidebar_open)
               if not self.voice_view.active else "break")
        r.bind("<Control-f>", self._focus_search)

    def _focus_search(self, event):
        if not self.voice_view.active and event.widget.winfo_toplevel() == self.root:
            self._set_sidebar(True)
            self.search_entry.focus_set()
            self.search_entry.selection_range(0, "end")
        return "break"
