"""DCF 投研终端 · 桌面启动器

一个零依赖 (仅 Python 标准库 + tkinter) 的 Windows 桌面启动器:
  - 牛图标窗口 (launcher/cow.ico,由 make_cow_icon.py 生成)
  - 一键启动后端 (FastAPI :8000) 与前端 (Next.js :3000)
  - 实时日志、健康状态指示灯
  - 打开浏览器、停止全部、退出

启动方式 (双击桌面快捷方式即调用本脚本):
  backend\.venv\Scripts\pythonw.exe launcher\cow_launcher.py
"""
import os
import sys
import subprocess
import threading
import queue
import time
import webbrowser
import urllib.request
import urllib.error
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox

# ---------- 路径 ----------
HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
BACKEND_DIR = os.path.join(PROJECT, "backend")
FRONTEND_DIR = os.path.join(PROJECT, "frontend")
VENV_PY = os.path.join(BACKEND_DIR, ".venv", "Scripts", "python.exe")
ICO = os.path.join(HERE, "app.ico")

BACKEND_URL = "http://localhost:8000"
FRONTEND_URL = "http://localhost:3001"
API_URL = "http://localhost:8000/api"

# Windows: 以无控制台窗口方式启动子进程
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# ---------- 全局状态 ----------
backend_proc = None
frontend_proc = None
log_queue: "queue.Queue" = queue.Queue()
npm_cache = None  # find_node 结果缓存
open_on_ready = False  # 前端就绪后自动打开浏览器

# ---------- 主题 (深色终端风) ----------
BG = "#0b0f14"
PANEL = "#121a22"
FG = "#d7e3ee"
MUTED = "#7d8da0"
ACCENT = "#4ea1ff"
GREEN = "#39d98a"
AMBER = "#f5b544"
RED = "#ff6b6b"
BORDER = "#22303c"


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def find_node():
    """定位 npm:先快速探测已知运行时,再查 PATH/常见目录,最后在 Codex 运行时目录递归搜索。"""
    global npm_cache
    if npm_cache is not None:
        return npm_cache

    # 1) 本机已知唯一可用的 Node 运行时(CodeBuddy 内置),快速探测避免全盘遍历
    codex_runtimes = os.path.join(
        os.environ.get("LOCALAPPDATA", ""), "OpenAI", "Codex", "runtimes"
    )
    if os.path.isdir(codex_runtimes):
        for root, _dirs, files in os.walk(codex_runtimes):
            if "npm.cmd" in files:
                npm_cache = os.path.join(root, "npm.cmd")
                return npm_cache
            if "node.exe" in files:
                # 无 npm.cmd 时退回 node.exe,start_frontend 会用 node <npm-cli.js>
                npm_cache = os.path.join(root, "node.exe")
                return npm_cache

    # 2) PATH
    import shutil
    for name in ("npm.cmd", "npm"):
        loc = shutil.which(name)
        if loc:
            npm_cache = loc
            return loc

    # 3) 常见安装位置
    candidates = [
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "nodejs", "npm.cmd"),
        os.path.join(os.environ.get("ProgramFiles", ""), "nodejs", "npm.cmd"),
        os.path.join(os.environ.get("APPDATA", ""), "npm", "npm.cmd"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Volta", "bin", "npm.cmd"),
    ]
    for c in candidates:
        if os.path.exists(c):
            npm_cache = c
            return c

    npm_cache = None
    return None


def is_up(url, path="/"):
    try:
        with urllib.request.urlopen(url + path, timeout=1.5) as r:
            return r.status < 500
    except Exception:
        return False


def log(msg, level="INFO"):
    log_queue.put(("LOG", level, msg))


def push_log():
    """主线程定时从队列取日志写入文本框 (tkinter 非线程安全)。"""
    try:
        while True:
            item = log_queue.get_nowait()
            if item[0] == "LOG":
                _, level, msg = item
                tag = {"ERROR": "err", "WARN": "warn", "OK": "ok"}.get(level, "info")
                _log_text.configure(state="normal")
                _log_text.insert("end", f"[{time.strftime('%H:%M:%S')}] {msg}\n", tag)
                _log_text.configure(state="disabled")
                _log_text.see("end")
    except queue.Empty:
        pass
    _root.after(120, push_log)


# ---------------------------------------------------------------------------
# 启动 / 停止
# ---------------------------------------------------------------------------
def _popen(cmd, cwd, env=None):
    return subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        creationflags=CREATE_NO_WINDOW,
    )


def _reader(proc, tag):
    try:
        for line in iter(proc.stdout.readline, ""):
            if line:
                log_queue.put(("LOG", "INFO", f"[{tag}] {line.rstrip()}"))
    except Exception:
        pass
    code = proc.poll()
    log_queue.put(("LOG", "WARN", f"[{tag}] 进程结束 (退出码 {code})"))


def start_backend():
    global backend_proc
    if backend_proc and backend_proc.poll() is None:
        log("后端已在运行", "WARN")
        return
    if not os.path.exists(VENV_PY):
        log("未找到后端 venv,请先运行 .\\scripts\\setup_local.ps1", "ERROR")
        messagebox.showerror("启动失败", "未找到 backend/.venv,请先执行本地初始化脚本。")
        return
    # 可选:初始化数据库表
    try:
        res = subprocess.run(
            [VENV_PY, "-m", "app.database.init"],
            cwd=BACKEND_DIR,
            capture_output=True,
            text=True,
            timeout=90,
            creationflags=CREATE_NO_WINDOW,
        )
        if res.returncode == 0:
            log("数据库初始化完成")
        else:
            msg = (res.stderr or "").strip().splitlines()
            msg = msg[-1] if msg else f"code {res.returncode}"
            log(f"数据库初始化跳过: {msg}", "WARN")
    except Exception as e:
        log(f"数据库初始化跳过: {e}", "WARN")
    backend_proc = _popen(
        [VENV_PY, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=BACKEND_DIR,
    )
    threading.Thread(target=_reader, args=(backend_proc, "BACKEND"), daemon=True).start()
    log("后端启动中 → http://localhost:8000")


def start_frontend():
    global frontend_proc
    if frontend_proc and frontend_proc.poll() is None:
        log("前端已在运行", "WARN")
        return
    if not os.path.exists(os.path.join(FRONTEND_DIR, ".next", "BUILD_ID")):
        log("前端尚未构建,请先运行 .\\launcher\\_build_fe.ps1 或 npm run build", "ERROR")
        messagebox.showerror("启动失败", "前端 .next 构建目录不存在。\n请先执行构建: .\\launcher\\_build_fe.ps1")
        return
    npm = find_node()
    if not npm:
        log("未找到 npm / node.js,请先安装 Node.js 并加入 PATH", "ERROR")
        messagebox.showerror("启动失败", "未找到 npm/node.js。\n请安装 Node.js (https://nodejs.org) 后重试。")
        return
    log(f"使用 node 启动器: {npm}")

    # 若找到的是 node.exe(无 npm.cmd),则用 node 直接运行 npm-cli.js
    # 端口避开 CodeBuddy 占用的 3000,固定用 3001
    ext = os.path.splitext(npm)[1].lower()
    if ext in (".exe", ""):
        npm_cli = os.path.join(os.path.dirname(npm), "node_modules", "npm", "bin", "npm-cli.js")
        if os.path.exists(npm_cli):
            cmd = [npm, npm_cli, "run", "start", "--", "--port", "3001"]
        else:
            cmd = [npm, os.path.join(os.path.dirname(npm), "npm-cli.js"), "run", "start", "--", "--port", "3001"]
    else:
        cmd = [npm, "run", "start", "--", "--port", "3001"]

    env = dict(os.environ)
    # 关键:本机 node 不在系统 PATH,npm 派生的 next 脚本需要 `node` 可执行
    node_bin = os.path.dirname(npm)
    env["PATH"] = node_bin + os.pathsep + env.get("PATH", "")
    env["NEXT_PUBLIC_API_URL"] = API_URL
    frontend_proc = _popen(cmd, cwd=FRONTEND_DIR, env=env)
    threading.Thread(target=_reader, args=(frontend_proc, "FRONTEND"), daemon=True).start()
    log("前端启动中 → http://localhost:3000 (生产模式)")


def start_all():
    global open_on_ready
    open_on_ready = True
    start_backend()
    start_frontend()


def open_browser():
    webbrowser.open(FRONTEND_URL)
    log(f"已在浏览器打开 {FRONTEND_URL}")


def stop_all():
    global backend_proc, frontend_proc
    for name, proc in (("后端", backend_proc), ("前端", frontend_proc)):
        if proc and proc.poll() is None:
            log(f"正在停止{name} ...")
            try:
                proc.terminate()
                proc.wait(timeout=8)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
    backend_proc = None
    frontend_proc = None
    log("已停止全部服务")


def on_close():
    stop_all()
    try:
        _root.destroy()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 健康状态轮询
# ---------------------------------------------------------------------------
def poll_health():
    global open_on_ready
    be = is_up(BACKEND_URL, "/docs")
    fe = is_up(FRONTEND_URL, "/")
    _set_dot(_be_dot, be, "后端 :8000")
    _set_dot(_fe_dot, fe, "前端 :3000")
    if fe and open_on_ready:
        open_on_ready = False
        open_browser()
    _root.after(2000, poll_health)


def _set_dot(label, ok, text):
    color = GREEN if ok else MUTED
    label.configure(text=("● " + text) if ok else ("○ " + text), fg=color)


# ---------------------------------------------------------------------------
# UI helpers
# ---------------------------------------------------------------------------
def _make_button(parent, text, command, fg=FG, accent=False, hover=True):
    """统一风格的命令按钮。"""
    bg = PANEL
    hover_bg = "#1a2630"
    border = ACCENT if accent else BORDER
    b = tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=hover_bg,
        activeforeground=ACCENT,
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=border,
        highlightcolor=ACCENT,
        font=("Segoe UI", 11),
        padx=10,
        pady=10,
        cursor="hand2",
    )

    def on_enter(_):
        if hover:
            b.configure(bg="#18222c")

    def on_leave(_):
        b.configure(bg=bg)

    b.bind("<Enter>", on_enter)
    b.bind("<Leave>", on_leave)
    return b


def _frame_label(parent, text):
    """带小标题的边框面板。"""
    outer = tk.Frame(parent, bg=BORDER, bd=1)
    inner = tk.Frame(outer, bg=PANEL)
    inner.pack(fill="both", expand=True, padx=1, pady=1)
    lbl = tk.Label(inner, text=text, bg=PANEL, fg=MUTED, font=("Consolas", 8),
                   anchor="w", padx=8, pady=2)
    lbl.pack(fill="x")
    return outer, inner


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------
def build_ui():
    global _root, _log_text, _be_dot, _fe_dot
    _root = tk.Tk()
    _root.title("DCF 投研终端 · 启动器")
    _root.configure(bg=BG)
    _root.geometry("620x640")
    _root.resizable(False, False)
    try:
        _root.iconbitmap(ICO)
    except Exception as e:
        log(f"加载图标失败: {e}", "WARN")

    # 使用 Segoe UI Variable / Consolas 作为等宽/终端字体
    FONT_HEADER = ("Segoe UI", 20, "bold")
    FONT_MONO = ("Consolas", 10)
    FONT_SMALL = ("Consolas", 9)

    # ========== 顶部标题栏 ==========
    header = tk.Frame(_root, bg=BG)
    header.pack(fill="x", padx=18, pady=(16, 8))

    prompt = tk.Label(header, text=">", bg=BG, fg=ACCENT, font=("Consolas", 22, "bold"))
    prompt.pack(side="left", anchor="n", pady=(2, 0))

    title_col = tk.Frame(header, bg=BG)
    title_col.pack(side="left", fill="y", padx=(10, 0))
    title = tk.Label(title_col, text="DCF 投研终端", bg=BG, fg=FG, font=FONT_HEADER)
    title.pack(anchor="w")
    sub = tk.Label(title_col, text="TERMINAL LAUNCHER  //  一键启动 · 估值工作台",
                   bg=BG, fg=MUTED, font=FONT_SMALL)
    sub.pack(anchor="w")

    version = tk.Label(header, text="v1.0", bg=BG, fg=MUTED, font=FONT_SMALL)
    version.pack(side="right", anchor="s", pady=(0, 4))

    # ========== 状态面板 ==========
    status_outer = tk.Frame(_root, bg=BORDER, bd=1)
    status_outer.pack(fill="x", padx=18, pady=8)
    status_inner = tk.Frame(status_outer, bg=PANEL)
    status_inner.pack(fill="both", expand=True, padx=1, pady=1)

    _be_dot = tk.Label(status_inner, text="○ 后端 :8000", bg=PANEL, fg=MUTED,
                       font=FONT_MONO, padx=14, pady=10, anchor="w")
    _be_dot.pack(side="left", fill="x", expand=True)
    tk.Frame(status_inner, bg=BORDER, width=1).pack(side="left", fill="y", padx=0, pady=6)
    _fe_dot = tk.Label(status_inner, text="○ 前端 :3000", bg=PANEL, fg=MUTED,
                       font=FONT_MONO, padx=14, pady=10, anchor="w")
    _fe_dot.pack(side="left", fill="x", expand=True)

    # ========== 控制面板 ==========
    ctrl_outer, ctrl_inner = _frame_label(_root, "SYSTEM CONTROL")
    ctrl_outer.pack(fill="x", padx=18, pady=8)

    btns = tk.Frame(ctrl_inner, bg=PANEL)
    btns.pack(fill="x", padx=10, pady=(6, 10))
    rows = [
        ("启动全部", start_all, ACCENT, True),
        ("后端", start_backend, FG, False),
        ("前端", start_frontend, FG, False),
        ("打开浏览器", open_browser, FG, False),
        ("停止全部", stop_all, AMBER, False),
        ("退出", on_close, MUTED, False),
    ]
    for i, (label, cmd, col, accent) in enumerate(rows):
        b = _make_button(btns, label, cmd, fg=col, accent=accent)
        b.grid(row=i // 3, column=i % 3, padx=4, pady=4, sticky="ew")
    for c in range(3):
        btns.columnconfigure(c, weight=1)

    # ========== 终端日志 ==========
    log_outer, log_inner = _frame_label(_root, "CONSOLE OUTPUT")
    log_outer.pack(fill="both", expand=True, padx=18, pady=(6, 8))

    _log_text = scrolledtext.ScrolledText(
        log_inner,
        bg="#080b0f",
        fg=FG,
        insertbackground=ACCENT,
        relief="flat",
        bd=0,
        font=("Consolas", 9),
        state="disabled",
        padx=8,
        pady=6,
    )
    _log_text.pack(fill="both", expand=True, padx=1, pady=1)
    _log_text.tag_config("info", foreground=FG)
    _log_text.tag_config("ok", foreground=GREEN)
    _log_text.tag_config("warn", foreground=AMBER)
    _log_text.tag_config("err", foreground=RED)

    # ========== 底栏 ==========
    footer = tk.Frame(_root, bg=BG)
    footer.pack(fill="x", padx=18, pady=(0, 12))
    footer_l = tk.Label(footer, text="READY  //  等待指令", bg=BG, fg=MUTED, font=FONT_SMALL)
    footer_l.pack(side="left")
    footer_r = tk.Label(footer, text="DCF Research Terminal", bg=BG, fg=MUTED, font=FONT_SMALL)
    footer_r.pack(side="right")

    _root.protocol("WM_DELETE_WINDOW", on_close)

    log("系统就绪。正在自动启动前后端并打开浏览器 ...")
    push_log()
    poll_health()
    _root.after(500, start_all)
    _root.mainloop()


if __name__ == "__main__":
    build_ui()
