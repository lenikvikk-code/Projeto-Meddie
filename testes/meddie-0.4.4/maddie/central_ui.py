"""Painel local de busca, aprovação e comparação dos pareceres."""

from __future__ import annotations

import sqlite3
import threading
from queue import SimpleQueue
from .codex_direto import executar
import tkinter as tk
from tkinter import messagebox, ttk

from .central import CLIENTS, TARGETS, CentralStore
from .obsidian import search_notes


class CentralDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.c = app.c
        self.px = app.px
        self.title("Meddie · Central de tarefas")
        self.configure(bg=self.c["bg"])
        self.transient(app.root)
        width, height = app.px(900), app.px(670)
        x = app.root.winfo_rootx() + max(0, (app.root.winfo_width() - width) // 2)
        y = app.root.winfo_rooty() + max(0, (app.root.winfo_height() - height) // 3)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(app.px(680), app.px(520))
        self.bind("<Escape>", lambda event: self.destroy())
        from .gui import set_titlebar
        set_titlebar(self, app.cfg.ui_theme == "escuro")

        style = ttk.Style(self)
        style.configure("Central.TNotebook", background=self.c["bg"], borderwidth=0,
                        tabmargins=(0, self.px(4), 0, 0))
        style.configure("Central.TNotebook.Tab", background=self.c["panel2"],
                        foreground=self.c["muted"], borderwidth=0,
                        padding=(self.px(16), self.px(9)), font=app.font(-1, "bold"))
        style.map("Central.TNotebook.Tab",
                  background=[("selected", self.c["accent"]), ("active", self.c["border"])],
                  foreground=[("selected", self.c["accent_fg"]), ("active", self.c["fg"])])

        self.store = CentralStore(app.base_dir / "central.sqlite3")
        self.hits = []
        shell = tk.Frame(self, bg=self.c["bg"])
        shell.pack(fill="both", expand=True, padx=self.px(18), pady=self.px(16))
        self._label(shell, "CENTRAL DE TAREFAS", color=self.c["accent"], bold=True).pack(anchor="w")
        self._label(shell, "Pesquise notas, prepare solicitações e acompanhe os pareceres.",
                    muted=True).pack(anchor="w", pady=(self.px(3), self.px(12)))
        self.tabs = ttk.Notebook(shell, style="Central.TNotebook")
        self.tabs.pack(fill="both", expand=True)
        self.search_tab, self.task_tab, self.results_tab = (
            tk.Frame(self.tabs, bg=self.c["bg"]) for _ in range(3)
        )
        self.tabs.add(self.search_tab, text="Obsidian")
        self.tabs.add(self.task_tab, text="Nova tarefa")
        self.tabs.add(self.results_tab, text="Pareceres")
        self._build_search()
        self._build_task()
        self._build_results()
        self.tabs.bind("<<NotebookTabChanged>>", self._on_tab)

    def _label(self, parent, text, *, muted=False, bold=False, color=None, **kw):
        return tk.Label(parent, text=text, bg=parent.cget("bg"),
                        fg=color or (self.c["muted"] if muted else self.c["fg"]),
                        font=self.app.font(-1 if muted else 0, "bold" if bold else "normal"),
                        anchor="w", justify="left", **kw)

    def _card(self, parent, title, *, bg=None):
        card = tk.Frame(parent, bg=bg or self.c["panel"], padx=self.px(12), pady=self.px(10))
        card.columnconfigure(0, weight=1)
        self._label(card, title.upper(), muted=True, bold=True).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, self.px(8)))
        return card

    def _text(self, parent, **kwargs):
        return tk.Text(
            parent, bg=self.c["entry_bg"], fg=self.c["fg"], insertbackground=self.c["fg"],
            selectbackground=self.c["accent_dark"], selectforeground="#ffffff",
            font=self.app.font(-1), highlightthickness=1,
            highlightbackground=self.c["border"], highlightcolor=self.c["accent"],
            borderwidth=0, relief="flat", padx=self.px(9), pady=self.px(8), **kwargs
        )

    def _listbox(self, parent, **kwargs):
        return tk.Listbox(
            parent, bg=self.c["entry_bg"], fg=self.c["fg"],
            selectbackground=self.c["accent_dark"], selectforeground="#ffffff",
            font=self.app.font(-1), activestyle="none", highlightthickness=1,
            highlightbackground=self.c["border"], highlightcolor=self.c["accent"],
            borderwidth=0, relief="flat", exportselection=False, **kwargs
        )

    @staticmethod
    def _set_text(widget, text):
        widget.configure(state="normal")
        widget.delete("1.0", tk.END)
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def _build_search(self):
        tab = self.search_tab
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=1)
        self._label(tab, "Encontre contexto nas suas notas",
                    bold=True).grid(row=0, column=0, sticky="w", padx=self.px(14),
                                    pady=(self.px(14), self.px(2)))
        self._label(tab, "A busca é local e considera apenas as notas do projeto Meddie.",
                    muted=True).grid(row=1, column=0, sticky="w", padx=self.px(14),
                                     pady=(0, self.px(10)))
        row = tk.Frame(tab, bg=self.c["panel"], padx=self.px(10), pady=self.px(10))
        row.grid(row=2, column=0, sticky="nsew", padx=self.px(14), pady=(0, self.px(12)))
        row.columnconfigure(0, weight=1)
        self.query = ttk.Entry(row)
        self.query.grid(row=0, column=0, sticky="ew", padx=(0, self.px(8)))
        self.query.bind("<Return>", lambda event: self._search())
        self.app.button(row, "Buscar", self._search, "primary").grid(row=0, column=1)

        results = tk.Frame(row, bg=self.c["panel"])
        results.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(self.px(12), 0))
        results.columnconfigure(0, weight=2)
        results.columnconfigure(1, weight=3)
        results.rowconfigure(0, weight=1)
        row.rowconfigure(1, weight=1)

        matches_card = self._card(results, "Trechos encontrados")
        matches_card.grid(row=0, column=0, sticky="nsew", padx=(0, self.px(6)))
        matches_card.rowconfigure(1, weight=1)
        matches_card.columnconfigure(0, weight=1)
        self.matches = self._listbox(matches_card)
        match_scroll = ttk.Scrollbar(matches_card, orient="vertical", command=self.matches.yview)
        self.matches.configure(yscrollcommand=match_scroll.set)
        self.matches.grid(row=1, column=0, sticky="nsew")
        match_scroll.grid(row=1, column=1, sticky="ns")
        self.matches.bind("<<ListboxSelect>>", self._show_hit)

        preview_card = self._card(results, "Prévia do trecho")
        preview_card.grid(row=0, column=1, sticky="nsew", padx=(self.px(6), 0))
        preview_card.rowconfigure(1, weight=1)
        preview_card.columnconfigure(0, weight=1)
        self.preview = self._text(preview_card, wrap="word", state="disabled", width=42)
        self.preview.grid(row=1, column=0, columnspan=2, sticky="nsew")
        self.app.button(preview_card, "Adicionar ao rascunho", self._include_hit, "flat").grid(
            row=2, column=0, columnspan=2, sticky="e", pady=(self.px(8), 0))
        self._set_text(self.preview, "Pesquise e selecione um trecho para ver a prévia.")

    def _build_task(self):
        tab = self.task_tab
        tab.columnconfigure(0, weight=1)
        self._label(tab, "Prepare uma tarefa para revisão",
                    bold=True).grid(row=0, column=0, sticky="w", padx=self.px(14),
                                    pady=(self.px(14), self.px(2)))
        self._label(tab, "O conteúdo só será compartilhado com o destino após sua aprovação.",
                    muted=True).grid(row=1, column=0, sticky="w", padx=self.px(14),
                                     pady=(0, self.px(12)))
        self._label(tab, "TÍTULO", muted=True, bold=True).grid(
            row=2, column=0, sticky="w", padx=self.px(14), pady=(0, self.px(4)))
        self.task_title = ttk.Entry(tab)
        self.task_title.grid(row=3, column=0, sticky="ew", padx=self.px(14), pady=(0, self.px(10)))
        self._label(tab, "PEDIDO PARA OS AGENTES", muted=True, bold=True).grid(
            row=4, column=0, sticky="w", padx=self.px(14), pady=(0, self.px(4)))
        self.question = self._text(tab, wrap="word", height=4)
        self.question.grid(row=5, column=0, sticky="nsew", padx=self.px(14), pady=(0, self.px(10)))
        context_label = tk.Frame(tab, bg=self.c["bg"])
        context_label.grid(row=6, column=0, sticky="ew", padx=self.px(14), pady=(0, self.px(4)))
        self._label(context_label, "CONTEXTO", muted=True, bold=True).pack(side="left")
        self._label(context_label, "Opcional", muted=True).pack(side="right")
        self.context = self._text(tab, wrap="word")
        self.context.grid(row=7, column=0, sticky="nsew", padx=self.px(14), pady=(0, self.px(10)))
        tab.rowconfigure(7, weight=1)
        row = tk.Frame(tab, bg=self.c["panel"], padx=self.px(10), pady=self.px(8))
        row.grid(row=8, column=0, sticky="ew", padx=self.px(14), pady=(0, self.px(12)))
        self._label(row, "Destino").pack(side="left")
        self.target = ttk.Combobox(row, values=TARGETS, state="readonly", width=10)
        self.target.set("codex")
        self.target.pack(side="left", padx=self.px(8))
        self.app.button(row, "Aprovar e liberar", self._approve, "primary").pack(side="right")

    def _build_results(self):
        tab = self.results_tab
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(5, weight=1)
        self._label(tab, "Tarefas e pareceres",
                    bold=True).grid(row=0, column=0, sticky="w", padx=self.px(14),
                                    pady=(self.px(14), self.px(2)))
        self._label(tab, "Acompanhe as respostas e gerencie o acesso concedido.",
                    muted=True).grid(row=1, column=0, sticky="w", padx=self.px(14),
                                     pady=(0, self.px(10)))
        task_card = self._card(tab, "Tarefas aprovadas")
        task_card.grid(row=2, column=0, sticky="ew", padx=self.px(14))
        task_card.columnconfigure(0, weight=1)
        self.tasks = self._listbox(task_card, height=4)
        self.tasks.grid(row=1, column=0, sticky="ew")
        self.tasks.bind("<<ListboxSelect>>", lambda event: self._show_task())
        self.entries: list[dict] = []
        row = tk.Frame(tab, bg=self.c["bg"])
        row.grid(row=3, column=0, sticky="ew", padx=self.px(14), pady=self.px(8))
        self.app.button(row, "Atualizar", self._refresh, "flat").pack(side="left")
        self.app.button(row, "Copiar ID", self._copy_id, "flat").pack(side="left", padx=self.px(6))
        self.run_button = self.app.button(row, "Executar no Codex", self._run_codex, "primary")
        self.run_button.pack(side="left")
        self.app.button(row, "Revogar acesso", self._revoke, "ghost").pack(side="right")
        details_card = self._card(tab, "Detalhes da tarefa")
        details_card.grid(row=4, column=0, sticky="ew", padx=self.px(14), pady=(0, self.px(8)))
        self.details = self._label(details_card, "Selecione uma tarefa para ver os detalhes.",
                                   muted=True, wraplength=self.px(830))
        self.details.grid(row=1, column=0, columnspan=2, sticky="ew")
        panes = tk.Frame(tab, bg=self.c["bg"])
        panes.grid(row=5, column=0, sticky="nsew", padx=self.px(14), pady=(0, self.px(12)))
        panes.columnconfigure(0, weight=1)
        panes.columnconfigure(1, weight=1)
        panes.rowconfigure(0, weight=1)
        self.answers = {}
        for column, agent in enumerate(CLIENTS):
            pane = self._card(panes, "Codex" if agent == "codex" else "Claude Code")
            pane.grid(row=0, column=column, sticky="nsew",
                      padx=(0, self.px(5)) if column == 0 else (self.px(5), 0))
            pane.rowconfigure(1, weight=1)
            pane.columnconfigure(0, weight=1)
            text = self._text(pane, wrap="word", state="disabled", width=38)
            scroll = ttk.Scrollbar(pane, command=text.yview)
            text.configure(yscrollcommand=scroll.set)
            text.grid(row=1, column=0, sticky="nsew")
            scroll.grid(row=1, column=1, sticky="ns")
            self.answers[agent] = text

    def _search(self):
        self.hits = []
        self.matches.delete(0, tk.END)
        self._set_text(self.preview, "Pesquise e selecione um trecho para ver a prévia.")
        if not self.query.get().strip():
            return
        try:
            self.hits = search_notes(self.query.get())
        except (OSError, sqlite3.Error) as exc:
            self._set_text(self.preview, f"Busca indisponível: {exc}")
            return
        for hit in self.hits:
            self.matches.insert(tk.END, f"{hit.note} · linha {hit.line} · {hit.excerpt[:75]}")
        if not self.hits:
            self._set_text(self.preview, "Nenhum trecho encontrado.")

    def _show_hit(self, event):
        if selected := self.matches.curselection():
            self._set_text(self.preview, self.hits[selected[0]].citation())

    def _include_hit(self):
        if selected := self.matches.curselection():
            hit = self.hits[selected[0]]
            separator = "\n\n" if self.context.get("1.0", "end-1c").strip() else ""
            self.context.insert("end-1c", separator + hit.citation())
            self.tabs.select(self.task_tab)

    def _approve(self):
        target = self.target.get()
        if not messagebox.askyesno(
            "Liberar tarefa",
            f"Destino: {target}. O título, o pedido e o contexto acima ficarão acessíveis "
            "a esse cliente MCP. Quando ele usar um modelo remoto, esse texto poderá sair do PC. "
            "Você aprova liberar exatamente o que está no rascunho?",
            parent=self,
        ):
            return
        try:
            task_id = self.store.approve(self.task_title.get(), self.question.get("1.0", "end-1c"),
                                         self.context.get("1.0", "end-1c"), target)
        except (ValueError, sqlite3.Error) as exc:
            messagebox.showerror("Central", str(exc), parent=self)
            return
        self.task_title.delete(0, tk.END)
        self.question.delete("1.0", tk.END)
        self.context.delete("1.0", tk.END)
        self.tabs.select(self.results_tab)
        self._refresh(task_id)

    def _on_tab(self, event):
        if self.tabs.select() == str(self.results_tab):
            self._refresh()

    def _selected(self):
        picked = self.tasks.curselection()
        return self.entries[picked[0]] if picked else None

    def _refresh(self, select_id=None):
        selected = self._selected()
        select_id = select_id or (selected["id"] if selected else None)
        try:
            self.entries = self.store.local_tasks()
        except sqlite3.Error as exc:
            self.details.configure(text=f"Central indisponível: {exc}")
            return
        self.tasks.delete(0, tk.END)
        chosen = 0
        for i, entry in enumerate(self.entries):
            state = "revogada" if entry["revoked"] else f"{entry['replies']} parecer(es)"
            self.tasks.insert(tk.END, f"{entry['title']} · {entry['target']} · {state}")
            if entry["id"] == select_id:
                chosen = i
        if self.entries:
            self.tasks.selection_set(chosen)
            self.tasks.see(chosen)
        self._show_task()

    def _show_task(self):
        selected = self._selected()
        for text in self.answers.values():
            self._set_text(text, "Nenhum parecer recebido.")
        if selected is None:
            self.details.configure(text="Nenhuma tarefa cadastrada.")
            return
        try:
            task, answers = self.store.local_details(selected["id"])
        except sqlite3.Error as exc:
            self.details.configure(text=f"Central indisponível: {exc}")
            return
        if task is None:
            return
        self.details.configure(text=f"ID: {task['id']}\nPedido: {task['question'][:280]}")
        for answer in answers:
            self._set_text(self.answers[answer["agent"]], answer["answer"])

    def _run_codex(self):
        selected = self._selected()
        if not selected or selected["revoked"] or selected["target"] == "claude":
            messagebox.showinfo("Codex", "Selecione uma tarefa liberada para Codex.", parent=self)
            return
        task_id = selected["id"]
        store = self.store
        status = SimpleQueue()
        self.run_button.configure(state="disabled", text="Codex em execução…")

        def worker():
            try:
                executar(store, task_id)
            except Exception as exc:
                status.put(str(exc))
            else:
                status.put("")

        def poll():
            if status.empty():
                self.after(250, poll)
                return
            error = status.get()
            self.run_button.configure(state="normal", text="Executar no Codex")
            self._refresh(task_id)
            if error:
                messagebox.showerror("Codex", error, parent=self)

        threading.Thread(target=worker, daemon=True).start()
        self.after(250, poll)

    def _copy_id(self):
        if selected := self._selected():
            self.clipboard_clear()
            self.clipboard_append(selected["id"])

    def _revoke(self):
        if not (selected := self._selected()) or selected["revoked"]:
            return
        try:
            self.store.revoke(selected["id"])
        except sqlite3.Error as exc:
            messagebox.showerror("Central", str(exc), parent=self)
            return
        self._refresh(selected["id"])
