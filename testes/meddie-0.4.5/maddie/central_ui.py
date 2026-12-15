"""Painel local de busca, aprovação e comparação dos pareceres."""

from __future__ import annotations

import sqlite3
import threading
from queue import SimpleQueue
import tkinter as tk
from tkinter import messagebox, ttk

from .capabilities import TaskState
from .codex_direto import ERRORS, codex_capability
from .central import CLIENTS, TARGETS, CentralStore
from .obsidian import search_notes


class CentralDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.title("Meddie · Central de tarefas")
        self.geometry("900x670")
        self.store = CentralStore(app.base_dir / "central.sqlite3")
        self.codex = codex_capability(self.store, getattr(app, "_central_stop", threading.Event()))
        self._jobs = SimpleQueue()
        self._running = set()
        self._searching = False
        self.hits = []
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=12, pady=12)
        self.search_tab, self.task_tab, self.results_tab = (ttk.Frame(self.tabs) for _ in range(3))
        self.tabs.add(self.search_tab, text="Obsidian")
        self.tabs.add(self.task_tab, text="Nova tarefa")
        self.tabs.add(self.results_tab, text="Pareceres")
        self._build_search()
        self._build_task()
        self._build_results()
        self.tabs.bind("<<NotebookTabChanged>>", self._on_tab)
        self.after(400, self._check_jobs)

    @staticmethod
    def _set_text(widget, text):
        widget.configure(state="normal")
        widget.delete("1.0", tk.END)
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def _build_search(self):
        tab = self.search_tab
        row = ttk.Frame(tab)
        row.pack(fill="x", pady=8, padx=8)
        self.query = ttk.Entry(row)
        self.query.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.query.bind("<Return>", lambda event: self._search())
        self.search_button = ttk.Button(row, text="Buscar", command=self._search)
        self.search_button.pack(side="right")
        ttk.Label(tab, text="Busca local em até 32 notas Markdown, 96 KiB por arquivo, 20 resultados.").pack(anchor="w", padx=8)
        self.matches = tk.Listbox(tab, height=9, exportselection=False)
        self.matches.pack(fill="x", padx=8, pady=8)
        self.matches.bind("<<ListboxSelect>>", self._show_hit)
        self.preview = tk.Text(tab, wrap="word", state="disabled", height=8)
        self.preview.pack(fill="both", expand=True, padx=8)
        ttk.Button(tab, text="Adicionar trecho ao rascunho", command=self._include_hit).pack(anchor="e", padx=8, pady=8)

    def _build_task(self):
        tab = self.task_tab
        ttk.Label(tab, text="Título").pack(anchor="w", padx=8, pady=(8, 0))
        self.task_title = ttk.Entry(tab)
        self.task_title.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Label(tab, text="Pedido para os agentes").pack(anchor="w", padx=8)
        self.question = tk.Text(tab, wrap="word", height=4)
        self.question.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Label(tab, text="Contexto que poderá ser enviado ao destino escolhido").pack(anchor="w", padx=8)
        self.context = tk.Text(tab, wrap="word")
        self.context.pack(fill="both", expand=True, padx=8)
        row = ttk.Frame(tab)
        row.pack(fill="x", padx=8, pady=8)
        ttk.Label(row, text="Destino").pack(side="left")
        self.target = ttk.Combobox(row, values=TARGETS, state="readonly", width=10)
        self.target.set("codex")
        self.target.pack(side="left", padx=8)
        ttk.Button(row, text="Aprovar e liberar no MCP", command=self._approve).pack(side="right")

    def _build_results(self):
        tab = self.results_tab
        self.tasks = tk.Listbox(tab, height=6, exportselection=False)
        self.tasks.pack(fill="x", padx=8, pady=8)
        self.tasks.bind("<<ListboxSelect>>", lambda event: self._show_task())
        self.entries: list[dict] = []
        row = ttk.Frame(tab)
        row.pack(fill="x", padx=8)
        ttk.Button(row, text="Atualizar", command=self._refresh).pack(side="left")
        ttk.Button(row, text="Copiar ID", command=self._copy_id).pack(side="left", padx=8)
        ttk.Button(row, text="Revogar acesso", command=self._revoke).pack(side="right")
        self.run_button = ttk.Button(row, text="Executar no Codex", command=self._run_codex)
        self.run_button.pack(side="left")
        self.cancel_button = ttk.Button(row, text="Cancelar execução", command=self._cancel)
        self.cancel_button.pack(side="left", padx=8)
        self.run_status = ttk.Label(tab, wraplength=830, justify="left")
        self.run_status.pack(fill="x", padx=8, pady=(6, 0))
        self.details = ttk.Label(tab, wraplength=830, justify="left")
        self.details.pack(fill="x", padx=8, pady=8)
        panes = ttk.Panedwindow(tab, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.answers = {}
        for agent in CLIENTS:
            pane = ttk.Labelframe(panes, text="Codex" if agent == "codex" else "Claude Code")
            text = tk.Text(pane, wrap="word", state="disabled", width=38)
            scroll = ttk.Scrollbar(pane, command=text.yview)
            text.configure(yscrollcommand=scroll.set)
            scroll.pack(side="right", fill="y")
            text.pack(fill="both", expand=True)
            panes.add(pane, weight=1)
            self.answers[agent] = text

    def _search(self):
        if self._searching:
            return
        self.hits = []
        self.matches.delete(0, tk.END)
        query = self.query.get().strip()
        if not query:
            self._set_text(self.preview, "")
            return
        self._searching = True
        self.search_button.configure(state="disabled")
        self._set_text(self.preview, "Buscando nas notas locais…")
        jobs = self._jobs

        def worker():
            try:
                hits = search_notes(query)
            except (OSError, sqlite3.Error, UnicodeError):
                hits = None
            jobs.put(("search", query, hits))

        threading.Thread(target=worker, daemon=True, name="meddie-obsidian").start()

    def _display_hits(self, query, hits):
        self._searching = False
        self.search_button.configure(state="normal")
        if self.query.get().strip() != query:
            self._set_text(self.preview, "")
            return
        if hits is None:
            self._set_text(self.preview, "Busca indisponível. Confira a pasta do Obsidian e o suporte a FTS5.")
            return
        self.hits = hits
        for hit in hits:
            self.matches.insert(tk.END, f"{hit.note} · linha {hit.line} · {hit.excerpt[:75]}")
        self._set_text(self.preview, "" if hits else "Nenhum trecho encontrado.")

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
        self.run_button.configure(state="disabled")
        self.cancel_button.configure(state="disabled")
        self.run_status.configure(text="")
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
        self._show_run(selected)
        for answer in answers:
            self._set_text(self.answers[answer["agent"]], answer["answer"])

    def _show_run(self, selected):
        self._observing = False
        if selected["target"] == "claude":
            self.run_status.configure(text="Claude Code · adaptador MCP")
            return
        task_id = selected["id"]
        try:
            run = self.store.run_details(task_id)
            state = TaskState(run["state"]) if run else self.codex.state(task_id)
        except sqlite3.Error:
            self.run_status.configure(text="Central indisponível.")
            return
        if task_id in self._running and not run:
            state = TaskState.WAITING
        self._observing = state in (TaskState.WAITING, TaskState.RUNNING)
        retry = state in (TaskState.APPROVED, TaskState.CANCELLED, TaskState.FAILED)
        self.run_button.configure(state="normal" if retry and task_id not in self._running else "disabled")
        self.cancel_button.configure(state="normal" if self._observing and run else "disabled")
        label = "Codex · " + state.value
        if run:
            label += f" · {run['duration']:.1f} s"
            if run["diagnostic"]:
                label += " · " + ERRORS.get(run["diagnostic"], ERRORS["interno"])
        self.run_status.configure(text=label)

    def _check_jobs(self):
        refresh = False
        while not self._jobs.empty():
            kind, key, result = self._jobs.get()
            if kind == "search":
                self._display_hits(key, result)
            else:
                self._running.discard(key)
                refresh = True
                if result:
                    messagebox.showerror("Codex", result, parent=self)
        if refresh:
            self._refresh()
        elif getattr(self, "_observing", False) and (selected := self._selected()):
            self._show_run(selected)
            if not self._observing:
                self._refresh()
        self.after(400, self._check_jobs)

    def _run_codex(self):
        selected = self._selected()
        if not selected or selected["revoked"] or selected["target"] == "claude":
            return
        task_id = selected["id"]
        if task_id in self._running:
            return
        self._running.add(task_id)
        jobs, codex = self._jobs, self.codex
        self.run_button.configure(state="disabled")
        self.run_status.configure(text="Codex · AGUARDANDO")

        def worker():
            try:
                codex.execute(task_id)
            except (ValueError, RuntimeError) as exc:
                jobs.put(("codex", task_id, str(exc)))
            except Exception:
                jobs.put(("codex", task_id, ERRORS["interno"]))
            else:
                jobs.put(("codex", task_id, ""))

        threading.Thread(target=worker, name="meddie-codex", daemon=False).start()
        self._observing = True

    def _cancel(self):
        if selected := self._selected():
            try:
                self.codex.cancel(selected["id"])
            except sqlite3.Error:
                messagebox.showerror("Codex", ERRORS["interno"], parent=self)
            self._refresh(selected["id"])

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
