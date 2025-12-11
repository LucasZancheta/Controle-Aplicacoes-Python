import os
import json
import subprocess
import threading
import queue
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from typing import Optional, List

import tkinter as tk
from tkinter import filedialog, messagebox
from tkinter.scrolledtext import ScrolledText

import ttkbootstrap as tb
from ttkbootstrap.constants import *


CONFIG_FILE = "apps_config.json"


@dataclass
class AppConfig:
    name: str
    project_dir: str
    python_path: str
    script_path: str
    run_mode: str = "python"  # "python" (script direto) ou "streamlit"
    # campos de histórico / estatísticas
    last_start: Optional[str] = None      # ISO datetime string
    last_stop: Optional[str] = None       # ISO datetime string
    total_run_seconds: float = 0.0        # acumulado de tempo rodando


class ManagedApp:
    def __init__(self, config: AppConfig):
        self.config = config
        self.process: Optional[subprocess.Popen] = None
        self.log_queue: "queue.Queue[str]" = queue.Queue()
        self.log_history: List[str] = []
        self.reader_thread: Optional[threading.Thread] = None
        self.start_time: Optional[datetime] = None  # início da execução atual
        self.status: str = "Parado"

    # ---------- Status / tempo ----------

    def is_running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def get_pid(self) -> Optional[int]:
        if self.is_running():
            return self.process.pid
        return None

    def get_uptime(self) -> timedelta:
        if not self.is_running() or not self.start_time:
            return timedelta(0)
        return datetime.now() - self.start_time

    def get_uptime_str(self) -> str:
        delta = self.get_uptime()
        total_seconds = int(delta.total_seconds())
        if total_seconds <= 0:
            return ""
        h = total_seconds // 3600
        m = (total_seconds % 3600) // 60
        s = total_seconds % 60
        return f"{h:02d}:{m:02d}:{s:02d}"

    def get_current_start_str(self) -> str:
        if not self.start_time:
            return ""
        return self.start_time.strftime("%d/%m %H:%M:%S")

    def get_last_start_str(self) -> str:
        if not self.config.last_start:
            return ""
        try:
            dt = datetime.fromisoformat(self.config.last_start)
            return dt.strftime("%d/%m %H:%M:%S")
        except Exception:
            return self.config.last_start

    def get_total_run_seconds(self) -> float:
        base = self.config.total_run_seconds
        if self.is_running() and self.start_time:
            base += self.get_uptime().total_seconds()
        return base

    def get_total_run_str(self) -> str:
        total_seconds = int(self.get_total_run_seconds())
        if total_seconds <= 0:
            return ""
        h = total_seconds // 3600
        m = (total_seconds % 3600) // 60
        s = total_seconds % 60
        return f"{h:02d}:{m:02d}:{s:02d}"

    # ---------- Controle de processo ----------

    def start(self):
        if self.is_running():
            return  # já está rodando

        if not os.path.isfile(self.config.python_path):
            raise FileNotFoundError(f"Python não encontrado: {self.config.python_path}")

        if not os.path.isfile(self.config.script_path):
            raise FileNotFoundError(f"Script não encontrado: {self.config.script_path}")

        if not os.path.isdir(self.config.project_dir):
            raise FileNotFoundError(f"Diretório do projeto não existe: {self.config.project_dir}")

        # Evita janela de console no Windows (se disponível)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        # Modo de execução: python direto ou streamlit
        if self.config.run_mode == "streamlit":
            # Usa o python do venv para rodar o módulo streamlit
            cmd = [self.config.python_path, "-m", "streamlit", "run", self.config.script_path]
        else:
            cmd = [self.config.python_path, self.config.script_path]

        self.process = subprocess.Popen(
            cmd,
            cwd=self.config.project_dir or None,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            creationflags=creationflags,
        )
        self.start_time = datetime.now()
        self.status = "Rodando"

        # registra na config
        self.config.last_start = self.start_time.isoformat()

        # Thread que lê a saída do processo
        self.reader_thread = threading.Thread(target=self._reader_loop, daemon=True)
        self.reader_thread.start()

    def _reader_loop(self):
        assert self.process is not None
        for line in self.process.stdout:
            self.log_queue.put(line)
        # Quando o processo termina
        self._on_process_exit()

    def _on_process_exit(self):
        # Atualiza status e total de tempo
        if self.start_time:
            elapsed = datetime.now() - self.start_time
            self.config.total_run_seconds += elapsed.total_seconds()
        self.config.last_stop = datetime.now().isoformat()
        self.status = "Parado"
        self.start_time = None
        self.log_queue.put("\n*** Processo finalizado ***\n")

    def stop(self):
        if not self.is_running():
            return

        try:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
        finally:
            if self.start_time:
                elapsed = datetime.now() - self.start_time
                self.config.total_run_seconds += elapsed.total_seconds()
            self.config.last_stop = datetime.now().isoformat()
            self.status = "Parado"
            self.process = None
            self.start_time = None


class AppDialog(tb.Toplevel):
    """
    Janela para adicionar / editar configuração de app.
    Faz validação dos caminhos e tenta inferir o project_dir.
    """

    def __init__(self, master, title="Aplicação", initial_config: Optional[AppConfig] = None):
        super().__init__(master)
        self.title(title)
        self.resizable(False, False)
        self.result: Optional[AppConfig] = None

        self.grab_set()  # modal

        # Campos
        self.var_name = tk.StringVar()
        self.var_project = tk.StringVar()
        self.var_python = tk.StringVar()
        self.var_script = tk.StringVar()
        self.var_run_mode = tk.StringVar(value="python")

        if initial_config:
            self.var_name.set(initial_config.name)
            self.var_project.set(initial_config.project_dir)
            self.var_python.set(initial_config.python_path)
            self.var_script.set(initial_config.script_path)
            self.var_run_mode.set(initial_config.run_mode or "python")

        frm = tb.Frame(self, padding=10, bootstyle="secondary")
        frm.grid(row=0, column=0, sticky=NSEW)

        # Nome
        tb.Label(frm, text="Nome da aplicação:").grid(row=0, column=0, sticky=W, pady=3)
        tb.Entry(frm, textvariable=self.var_name, width=45).grid(row=0, column=1, columnspan=2, sticky=EW, pady=3)

        # Projeto
        tb.Label(frm, text="Diretório do projeto:").grid(row=1, column=0, sticky=W, pady=3)
        tb.Entry(frm, textvariable=self.var_project, width=45).grid(row=1, column=1, sticky=EW, pady=3)
        tb.Button(frm, text="Procurar", command=self._browse_project,
                  bootstyle="warning-outline").grid(row=1, column=2, padx=4)

        # Python (venv)
        tb.Label(frm, text="Python do venv:").grid(row=2, column=0, sticky=W, pady=3)
        tb.Entry(frm, textvariable=self.var_python, width=45).grid(row=2, column=1, sticky=EW, pady=3)
        tb.Button(frm, text="Procurar", command=self._browse_python,
                  bootstyle="warning-outline").grid(row=2, column=2, padx=4)

        # Script
        tb.Label(frm, text="Script principal (app.py):").grid(row=3, column=0, sticky=W, pady=3)
        tb.Entry(frm, textvariable=self.var_script, width=45).grid(row=3, column=1, sticky=EW, pady=3)
        tb.Button(frm, text="Procurar", command=self._browse_script,
                  bootstyle="warning-outline").grid(row=3, column=2, padx=4)

        # Tipo de execução
        tb.Label(frm, text="Tipo de execução:").grid(row=4, column=0, sticky=W, pady=3)

        self.combo_run_mode = tb.Combobox(frm, state="readonly", width=43)
        self.combo_run_mode["values"] = [
            "Python (script direto)",
            "Streamlit (python -m streamlit run)"
        ]
        # Seleção inicial baseada em var_run_mode
        if self.var_run_mode.get() == "streamlit":
            self.combo_run_mode.set("Streamlit (python -m streamlit run)")
        else:
            self.combo_run_mode.set("Python (script direto)")

        self.combo_run_mode.grid(row=4, column=1, columnspan=2, sticky=EW, pady=3)

        # Botões
        btn_frame = tb.Frame(frm)
        btn_frame.grid(row=5, column=0, columnspan=3, pady=(12, 0), sticky=E)

        tb.Button(btn_frame, text="Cancelar", command=self.destroy,
                  bootstyle="warning-outline").grid(row=0, column=0, padx=5)
        tb.Button(btn_frame, text="Salvar", command=self._on_save,
                  bootstyle="success-outline").grid(row=0, column=1)

        for i in range(3):
            frm.columnconfigure(i, weight=1)

        self.bind("<Return>", lambda e: self._on_save())
        self.bind("<Escape>", lambda e: self.destroy())

    def _browse_project(self):
        folder = filedialog.askdirectory(title="Selecione o diretório do projeto")
        if folder:
            self.var_project.set(folder)

    def _browse_python(self):
        file = filedialog.askopenfilename(
            title="Selecione o Python do venv",
            filetypes=[("Python", "python*"), ("Todos os arquivos", "*.*")]
        )
        if file:
            self.var_python.set(file)

    def _browse_script(self):
        file = filedialog.askopenfilename(
            title="Selecione o script principal (app.py)",
            filetypes=[("Python", "*.py"), ("Todos os arquivos", "*.*")]
        )
        if file:
            self.var_script.set(file)
            # Sugere automaticamente o diretório do projeto com base no script
            script_dir = os.path.dirname(file)
            if script_dir and not self.var_project.get():
                self.var_project.set(script_dir)

    def _on_save(self):
        name = self.var_name.get().strip()
        project = self.var_project.get().strip()
        python = self.var_python.get().strip()
        script = self.var_script.get().strip()

        if not name or not python or not script:
            messagebox.showerror("Erro", "Preencha ao menos: Nome, Python e Script principal.")
            return

        # Normaliza caminhos
        python = os.path.abspath(python)
        script = os.path.abspath(script)

        # Se não informou project_dir, tenta inferir do script
        if not project:
            project = os.path.dirname(script)
        project = os.path.abspath(project)

        # --- Validações dos caminhos ---
        if not os.path.isfile(python):
            messagebox.showerror("Erro", f"Python do venv não encontrado:\n{python}")
            return

        if not os.path.isfile(script):
            messagebox.showerror("Erro", f"Script principal não encontrado:\n{script}")
            return

        if not os.path.isdir(project):
            messagebox.showerror("Erro", f"Diretório do projeto não existe:\n{project}")
            return

        display_mode = self.combo_run_mode.get()
        if "Streamlit" in display_mode:
            run_mode = "streamlit"
        else:
            run_mode = "python"

        self.result = AppConfig(
            name=name,
            project_dir=project,
            python_path=python,
            script_path=script,
            run_mode=run_mode,
        )
        self.destroy()


class AppsAdminView(tb.Frame):
    """
    Tela de cadastro/gestão das aplicações, dentro da mesma janela.
    Mostra tabela com caminhos e permite Adicionar / Editar / Remover / Ver JSON.
    """

    def __init__(self, parent, manager: "ManagerWindow"):
        super().__init__(parent, padding=5)
        self.manager = manager

        style = tb.Style()
        style.configure("Admin.Treeview", rowheight=26, font=("Segoe UI", 10))
        style.configure("Admin.Treeview.Heading", font=("Segoe UI", 10, "bold"))

        self._build_ui()

    def _build_ui(self):
        header = tb.Frame(self, padding=(5, 10))
        header.pack(fill=X)

        tb.Label(
            header,
            text="Cadastro de aplicações",
            font=("Segoe UI Semibold", 14)
        ).pack(side=LEFT, padx=5)

        tb.Button(
            header,
            text="Voltar para execução",
            bootstyle="warning-outline",
            command=self.manager._show_main_view,
        ).pack(side=RIGHT, padx=5)

        main = tb.Labelframe(self, padding=10, text="Aplicações cadastradas", bootstyle="info")
        main.pack(fill=BOTH, expand=True, pady=(5, 5))

        # Tabela
        self.tree = tb.Treeview(
            main,
            style="Admin.Treeview",
            columns=("name", "project_dir", "python_path", "script_path", "total_run"),
            show="headings",
        )
        self.tree.heading("name", text="Nome")
        self.tree.heading("project_dir", text="Diretório do projeto")
        self.tree.heading("python_path", text="Python venv")
        self.tree.heading("script_path", text="Script principal")
        self.tree.heading("total_run", text="Tempo total rodado")

        self.tree.column("name", width=200, anchor=W)
        self.tree.column("project_dir", width=280, anchor=W)
        self.tree.column("python_path", width=250, anchor=W)
        self.tree.column("script_path", width=250, anchor=W)
        self.tree.column("total_run", width=140, anchor=CENTER)

        self.tree.pack(side=LEFT, fill=BOTH, expand=True)

        scroll = tb.Scrollbar(main, orient="vertical", command=self.tree.yview)
        scroll.pack(side=RIGHT, fill=Y)
        self.tree.configure(yscrollcommand=scroll.set)

        # Barra de botões
        btn_frame = tb.Frame(self, padding=(10, 5))
        btn_frame.pack(fill=X)

        tb.Button(btn_frame, text="Adicionar", bootstyle="success-outline",
                  command=self._add_app).pack(side=LEFT, padx=5)
        tb.Button(btn_frame, text="Editar", bootstyle="warning-outline",
                  command=self._edit_app).pack(side=LEFT, padx=5)
        tb.Button(btn_frame, text="Remover", bootstyle="danger-outline",
                  command=self._remove_app).pack(side=LEFT, padx=5)

        tb.Separator(btn_frame, orient=VERTICAL).pack(side=LEFT, fill=Y, padx=10)
        tb.Button(btn_frame, text="Ver JSON", bootstyle="info-outline",
                  command=self.manager._show_json).pack(side=LEFT, padx=5)

        self.tree.bind("<Double-1>", lambda e: self._edit_app())

    def refresh(self):
        self._refresh_tree()

    def _refresh_tree(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        for idx, cfg in enumerate(self.manager.apps):
            total_seconds = int(cfg.total_run_seconds)
            if total_seconds > 0:
                h = total_seconds // 3600
                m = (total_seconds % 3600) // 60
                s = total_seconds % 60
                total_run_str = f"{h:02d}:{m:02d}:{s:02d}"
            else:
                total_run_str = ""

            self.tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(cfg.name, cfg.project_dir, cfg.python_path, cfg.script_path, total_run_str),
            )

    def _get_selected_index(self) -> Optional[int]:
        sel = self.tree.selection()
        if not sel:
            return None
        try:
            return int(sel[0])
        except (ValueError, TypeError):
            return None

    def _add_app(self):
        dlg = AppDialog(self, title="Adicionar aplicação")
        self.wait_window(dlg)

        if dlg.result:
            self.manager.apps.append(dlg.result)
            self.manager.managed_apps.append(ManagedApp(dlg.result))
            self.manager._save_config()
            self.manager._refresh_tree()
            self._refresh_tree()

    def _edit_app(self):
        idx = self._get_selected_index()
        if idx is None or not (0 <= idx < len(self.manager.apps)):
            messagebox.showwarning("Aviso", "Selecione uma aplicação para editar.")
            return

        cfg = self.manager.apps[idx]
        dlg = AppDialog(self, title="Editar aplicação", initial_config=cfg)
        self.wait_window(dlg)

        if dlg.result:
            # mantém histórico existente
            dlg.result.last_start = cfg.last_start
            dlg.result.last_stop = cfg.last_stop
            dlg.result.total_run_seconds = cfg.total_run_seconds

            self.manager.apps[idx] = dlg.result
            # Para a app antiga (se estiver rodando) e recria
            was_running = self.manager.managed_apps[idx].is_running()
            if was_running:
                self.manager.managed_apps[idx].stop()
            self.manager.managed_apps[idx] = ManagedApp(dlg.result)
            self.manager._save_config()
            self.manager._refresh_tree()
            self._refresh_tree()

    def _remove_app(self):
        idx = self._get_selected_index()
        if idx is None or not (0 <= idx < len(self.manager.apps)):
            messagebox.showwarning("Aviso", "Selecione uma aplicação para remover.")
            return

        cfg = self.manager.apps[idx]
        if not messagebox.askyesno("Confirmar", f"Remover a aplicação '{cfg.name}'?"):
            return

        # Para se estiver rodando
        self.manager.managed_apps[idx].stop()

        self.manager.apps.pop(idx)
        self.manager.managed_apps.pop(idx)
        if self.manager.current_index == idx:
            self.manager.current_index = None
        self.manager._save_config()
        self.manager._refresh_tree()
        self._refresh_tree()
        self.manager._reload_log_view()


class ManagerWindow(tb.Window):
    def __init__(self):
        super().__init__(themename="superhero")
        self.title("Gerenciador de Aplicações Python")
        self.geometry("1200x750")

        # estilo geral
        style = tb.Style()
        style.configure(".", font=("Segoe UI", 11))
        style.configure("Treeview.Heading", font=("Segoe UI", 11, "bold"))
        style.configure("Treeview", rowheight=28)

        self.apps: List[AppConfig] = []
        self.managed_apps: List[ManagedApp] = []
        self.current_index: Optional[int] = None

        self.main_view: Optional[tb.Frame] = None
        self.admin_view: Optional[AppsAdminView] = None

        self._build_ui()
        self._load_config()
        self._refresh_tree()

        # Loop de atualização de logs e status
        self.after(300, self._poll_logs_and_status)

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------- UI ----------

    def _build_ui(self):
        root = tb.Frame(self, padding=10)
        root.pack(fill=BOTH, expand=True)

        # Cabeçalho
        header = tb.Frame(root, padding=(5, 5))
        header.pack(fill=X)

        tb.Label(
            header,
            text="Gerenciador de Aplicações Python",
            font=("Segoe UI Semibold", 16)
        ).pack(side=LEFT, padx=5)

        self.lbl_summary = tb.Label(header, text="", font=("Segoe UI", 10))
        self.lbl_summary.pack(side=RIGHT, padx=5)

        # Container para trocar de visão
        self.content = tb.Frame(root)
        self.content.pack(fill=BOTH, expand=True, pady=(5, 0))

        # ---- Main view (execução) ----
        self.main_view = tb.Frame(self.content)
        self.main_view.pack(fill=BOTH, expand=True)

        # Barra de controles no topo da main_view
        controls = tb.Labelframe(self.main_view, text="Controles de execução", padding=8, bootstyle="secondary")
        controls.pack(fill=X)

        tb.Button(
            controls, text="Iniciar",
            bootstyle="success-outline",
            command=self._start_selected
        ).pack(side=LEFT, padx=5, pady=2)

        tb.Button(
            controls, text="Parar",
            bootstyle="danger-outline",
            command=self._stop_selected
        ).pack(side=LEFT, padx=5, pady=2)

        tb.Button(
            controls, text="Reiniciar",
            bootstyle="warning-outline",
            command=self._restart_selected
        ).pack(side=LEFT, padx=5, pady=2)

        tb.Separator(controls, orient=VERTICAL).pack(side=LEFT, fill=Y, padx=10)

        tb.Button(
            controls, text="Gerenciar aplicações...",
            bootstyle="info-outline",
            command=self._show_admin_view
        ).pack(side=LEFT, padx=5, pady=2)

        # Área abaixo: painel com tabela em cima e logs embaixo
        content = tb.Frame(self.main_view)
        content.pack(fill=BOTH, expand=True, pady=(10, 0))

        pw = tb.Panedwindow(content, orient="vertical", bootstyle="info")
        pw.pack(fill=BOTH, expand=True)

        apps_container = tb.Labelframe(pw, text="Aplicações", padding=5, bootstyle="info")
        logs_container = tb.Labelframe(pw, text="Logs", padding=8, bootstyle="secondary")

        pw.add(apps_container, weight=3)
        pw.add(logs_container, weight=2)

        # --- Tabela de aplicações (em cima) ---
        self.tree = tb.Treeview(
            apps_container,
            columns=("name", "status", "pid", "current_start", "last_start", "uptime", "total_run"),
            show="headings",
            height=12,
        )
        self.tree.heading("name", text="Nome")
        self.tree.heading("status", text="Status")
        self.tree.heading("pid", text="PID")
        self.tree.heading("current_start", text="Início atual")
        self.tree.heading("last_start", text="Último início")
        self.tree.heading("uptime", text="Tempo em execução")
        self.tree.heading("total_run", text="Tempo total rodado")

        self.tree.column("name", width=220, anchor=W)
        self.tree.column("status", width=90, anchor=CENTER)
        self.tree.column("pid", width=70, anchor=CENTER)
        self.tree.column("current_start", width=140, anchor=CENTER)
        self.tree.column("last_start", width=140, anchor=CENTER)
        self.tree.column("uptime", width=140, anchor=CENTER)
        self.tree.column("total_run", width=150, anchor=CENTER)

        self.tree.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar = tb.Scrollbar(apps_container, orient="vertical", command=self.tree.yview)
        scrollbar.pack(side=RIGHT, fill=Y)
        self.tree.configure(yscrollcommand=scrollbar.set)

        # cores por status
        self.tree.tag_configure("running", background="#1e4620", foreground="white")
        self.tree.tag_configure("stopped", background="#4a1f1f", foreground="white")

        self.tree.bind("<<TreeviewSelect>>", self._on_select_app)

        # --- Logs (embaixo) ---
        logs_top = tb.Frame(logs_container)
        logs_top.pack(fill=X, pady=(0, 5))

        tb.Button(
            logs_top,
            text="Limpar logs da aplicação selecionada",
            bootstyle="warning-outline",
            command=self._clear_logs_selected,
        ).pack(side=RIGHT)

        self.log_text = ScrolledText(logs_container, state="disabled", wrap="word", height=10)
        self.log_text.configure(font=("Consolas", 10))
        self.log_text.pack(fill=BOTH, expand=True)

        # ---- Admin view (cadastro) ----
        self.admin_view = AppsAdminView(self.content, manager=self)
        # Começa oculto (só mostra quando chamar _show_admin_view)

    # ---------- Troca de visão ----------

    def _show_main_view(self):
        self.admin_view.pack_forget()
        self.main_view.pack(fill=BOTH, expand=True)
        self._update_summary()

    def _show_admin_view(self):
        self.main_view.pack_forget()
        self.admin_view.pack(fill=BOTH, expand=True)
        self.admin_view.refresh()

    # ---------- Configuração (JSON) ----------

    def _load_config(self):
        if not os.path.isfile(CONFIG_FILE):
            return

        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            messagebox.showerror("Erro", f"Não foi possível ler {CONFIG_FILE}:\n{e}")
            return

        self.apps.clear()
        self.managed_apps.clear()

        for item in data:
            try:
                allowed_keys = {
                    "name", "project_dir", "python_path", "script_path",
                    "run_mode", "last_start", "last_stop", "total_run_seconds"
                }
                filtered = {k: v for k, v in item.items() if k in allowed_keys}
                cfg = AppConfig(**filtered)
                self.apps.append(cfg)
                self.managed_apps.append(ManagedApp(cfg))
            except TypeError:
                continue

    def _save_config(self):
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump([asdict(a) for a in self.apps], f, indent=2, ensure_ascii=False)
        except Exception as e:
            messagebox.showerror("Erro", f"Não foi possível salvar {CONFIG_FILE}:\n{e}")

    # ---------- Visualização do JSON ----------

    def _show_json(self):
        data = [asdict(a) for a in self.apps]
        json_text = json.dumps(data, indent=2, ensure_ascii=False)

        win = tb.Toplevel(self)
        win.title(f"Configuração - {CONFIG_FILE}")
        win.geometry("800x600")

        frm = tb.Frame(win, padding=10)
        frm.pack(fill=BOTH, expand=True)

        lbl = tb.Label(frm, text=f"Visualização do arquivo: {os.path.abspath(CONFIG_FILE)}")
        lbl.pack(anchor=W, pady=(0, 5))

        txt = ScrolledText(frm, wrap="word")
        txt.pack(fill=BOTH, expand=True)
        txt.configure(font=("Consolas", 10))

        txt.insert("1.0", json_text)
        txt.configure(state="disabled")  # somente leitura

        btn_close = tb.Button(frm, text="Fechar", command=win.destroy, bootstyle="secondary-outline")
        btn_close.pack(anchor=E, pady=5)

    # ---------- Treeview / seleção ----------

    def _refresh_tree(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        for idx, managed in enumerate(self.managed_apps):
            cfg = managed.config
            status = managed.status
            pid = managed.get_pid() or ""
            current_start = managed.get_current_start_str()
            last_start = managed.get_last_start_str()
            uptime = managed.get_uptime_str()
            total_run = managed.get_total_run_str()

            tag = "running" if status == "Rodando" else "stopped"

            self.tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(cfg.name, status, pid, current_start, last_start, uptime, total_run),
                tags=(tag,),
            )

        self._update_summary()

    def _update_summary(self):
        running = sum(1 for m in self.managed_apps if m.status == "Rodando")
        total = len(self.managed_apps)
        self.lbl_summary.config(text=f"{running} rodando / {total} cadastradas")

    def _on_select_app(self, event=None):
        idx = self._get_selected_index()
        self.current_index = idx
        self._reload_log_view()

    def _get_selected_index(self) -> Optional[int]:
        sel = self.tree.selection()
        if not sel:
            return None
        try:
            return int(sel[0])
        except (ValueError, TypeError):
            return None

    # ---------- Logs ----------

    def _append_log(self, text: str):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", text)
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _reload_log_view(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")

        if self.current_index is not None and 0 <= self.current_index < len(self.managed_apps):
            managed = self.managed_apps[self.current_index]
            self.log_text.insert("end", "".join(managed.log_history))

        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _clear_logs_selected(self):
        idx = self._get_selected_index()
        if idx is None or not (0 <= idx < len(self.managed_apps)):
            messagebox.showwarning("Aviso", "Selecione uma aplicação para limpar os logs.")
            return

        managed = self.managed_apps[idx]
        managed.log_history.clear()
        while not managed.log_queue.empty():
            try:
                managed.log_queue.get_nowait()
            except queue.Empty:
                break

        if self.current_index == idx:
            self._reload_log_view()

    def _poll_logs_and_status(self):
        # Pega logs das filas e atualiza status/uptime na árvore
        for idx, managed in enumerate(self.managed_apps):
            # logs novos
            while not managed.log_queue.empty():
                line = managed.log_queue.get()
                managed.log_history.append(line)
                if self.current_index == idx:
                    self._append_log(line)

            # Atualiza linha da tree (status, tempos e cor)
            try:
                item_id = str(idx)
                if item_id in self.tree.get_children():
                    status = managed.status
                    pid = managed.get_pid() or ""
                    current_start = managed.get_current_start_str()
                    last_start = managed.get_last_start_str()
                    uptime = managed.get_uptime_str()
                    total_run = managed.get_total_run_str()

                    self.tree.set(item_id, "status", status)
                    self.tree.set(item_id, "pid", pid)
                    self.tree.set(item_id, "current_start", current_start)
                    self.tree.set(item_id, "last_start", last_start)
                    self.tree.set(item_id, "uptime", uptime)
                    self.tree.set(item_id, "total_run", total_run)

                    tag = "running" if status == "Rodando" else "stopped"
                    self.tree.item(item_id, tags=(tag,))
            except Exception:
                pass

        self._update_summary()
        # Reagenda
        self.after(300, self._poll_logs_and_status)

    # ---------- Ações de controle ----------

    def _get_selected_managed(self) -> Optional[ManagedApp]:
        idx = self._get_selected_index()
        if idx is None:
            messagebox.showwarning("Aviso", "Selecione uma aplicação na lista.")
            return None
        if not (0 <= idx < len(self.managed_apps)):
            return None
        return self.managed_apps[idx]

    def _start_selected(self):
        managed = self._get_selected_managed()
        if not managed:
            return
        try:
            managed.start()
        except FileNotFoundError as e:
            messagebox.showerror("Erro", str(e))
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao iniciar a aplicação:\n{e}")

        self._save_config()
        self._refresh_tree()

    def _stop_selected(self):
        managed = self._get_selected_managed()
        if not managed:
            return
        managed.stop()
        self._save_config()
        self._refresh_tree()

    def _restart_selected(self):
        managed = self._get_selected_managed()
        if not managed:
            return
        managed.stop()
        try:
            managed.start()
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao reiniciar a aplicação:\n{e}")
        self._save_config()
        self._refresh_tree()

    # ---------- Encerramento ----------

    def _on_close(self):
        # Para todos os processos antes de sair
        for managed in self.managed_apps:
            managed.stop()
        self._save_config()
        self.destroy()


if __name__ == "__main__":
    app = ManagerWindow()
    app.mainloop()
