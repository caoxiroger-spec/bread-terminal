"""DCF 投研终端 · 桌面程序入口

双击 exe 后:
  1. 弹出加载窗口(圆形小狗图标)
  2. 自动启动后端 (uvicorn :8000) 与前端 (Next.js :3001, 生产模式)
  3. 服务就绪后用内置 WebView 打开终端界面,无需浏览器

打包: pyinstaller --onefile --windowed --icon app.ico dcf_terminal_app.py
"""
import os
import sys
import time
import shutil
import subprocess
import urllib.request
import urllib.error

# ---------- 路径推导: exe / 脚本所在目录为 launcher,项目根为其上级 ----------
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(APP_DIR)
BACKEND_DIR = os.path.join(PROJECT, "backend")
FRONTEND_DIR = os.path.join(PROJECT, "frontend")
VENV_PY = os.path.join(BACKEND_DIR, ".venv", "Scripts", "python.exe")
ICO = os.path.join(APP_DIR, "app.ico")

BACKEND_URL = "http://127.0.0.1:8000"
FRONTEND_URL = "http://127.0.0.1:3001"
API_URL = "http://127.0.0.1:8000/api"

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_node_cache = None


def find_node():
    """定位 npm:先探测已知运行时,再查 PATH,最后在 CodeBuddy 运行时目录递归搜索。"""
    global _node_cache
    if _node_cache is not None:
        return _node_cache

    codex_runtimes = os.path.join(
        os.environ.get("LOCALAPPDATA", ""), "OpenAI", "Codex", "runtimes"
    )
    if os.path.isdir(codex_runtimes):
        for root, _dirs, files in os.walk(codex_runtimes):
            if "npm.cmd" in files:
                _node_cache = os.path.join(root, "npm.cmd")
                return _node_cache
            if "node.exe" in files:
                _node_cache = os.path.join(root, "node.exe")
                return _node_cache

    for name in ("npm.cmd", "npm"):
        loc = shutil.which(name)
        if loc:
            _node_cache = loc
            return loc

    candidates = [
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "nodejs", "npm.cmd"),
        os.path.join(os.environ.get("ProgramFiles", ""), "nodejs", "npm.cmd"),
        os.path.join(os.environ.get("APPDATA", ""), "npm", "npm.cmd"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Volta", "bin", "npm.cmd"),
    ]
    for c in candidates:
        if os.path.exists(c):
            _node_cache = c
            return c
    return None


def is_up(url, path="/", timeout=1.5):
    try:
        with urllib.request.urlopen(url + path, timeout=timeout) as r:
            return r.status < 500
    except Exception:
        return False


def _popen(cmd, cwd, env=None):
    return subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW,
    )


def start_backend():
    if not os.path.exists(VENV_PY):
        raise RuntimeError("未找到 backend/.venv,请先运行 scripts/setup_local.ps1")
    try:
        subprocess.run(
            [VENV_PY, "-m", "app.database.init"],
            cwd=BACKEND_DIR,
            capture_output=True,
            timeout=90,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception:
        pass
    return _popen(
        [VENV_PY, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=BACKEND_DIR,
    )


def start_frontend():
    if not os.path.exists(os.path.join(FRONTEND_DIR, ".next", "BUILD_ID")):
        raise RuntimeError("前端尚未构建,请先运行 .\\launcher\\_build_fe.ps1")
    npm = find_node()
    if not npm:
        raise RuntimeError("未找到 npm/node.js")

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
    node_bin = os.path.dirname(npm)
    env["PATH"] = node_bin + os.pathsep + env.get("PATH", "")
    env["NEXT_PUBLIC_API_URL"] = API_URL
    return _popen(cmd, cwd=FRONTEND_DIR, env=env)


def wait_up(url, path, timeout=120, step=0.8):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if is_up(url, path):
            return True
        time.sleep(step)
    return False


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------
DEBUG = "--debug" in sys.argv

def run_terminal():
    """加载窗口 + 自动启动服务 + 内置 WebView 打开终端。"""
    if DEBUG:
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--remote-debugging-port=9223"
    import tkinter as tk

    root = tk.Tk()
    root.title("DCF 投研终端")
    root.geometry("400x240")
    root.resizable(False, False)
    root.configure(bg="#0b0f14")
    try:
        root.iconbitmap(ICO)
    except Exception:
        pass

    box = tk.Frame(root, bg="#121a22", highlightthickness=1, highlightbackground="#22303c")
    box.place(relx=0.5, rely=0.5, anchor="center", width=330, height=160)

    title = tk.Label(box, text="DCF 投研终端", bg="#121a22", fg="#d7e3ee",
                     font=("Segoe UI", 16, "bold"))
    title.pack(pady=(24, 6))

    status = tk.Label(box, text="正在启动服务 ...", bg="#121a22", fg="#7d8da0",
                      font=("Segoe UI", 10))
    status.pack(pady=(0, 6))

    tip = tk.Label(box, text="自动启动后端 + 前端,就绪后打开终端", bg="#121a22", fg="#4ea1ff",
                   font=("Segoe UI", 9))
    tip.pack(pady=(0, 10))

    root.update()

    def show(msg):
        status.config(text=msg)
        root.update()

    try:
        show("正在启动后端 (:8000) ...")
        be_proc = start_backend()
        if not wait_up(BACKEND_URL, "/docs", timeout=90):
            show("后端启动失败,请查看错误日志")
            time.sleep(2)
            root.destroy()
            return 1

        show("后端已就绪,正在启动前端 (:3001) ...")
        fe_proc = start_frontend()
        if not wait_up(FRONTEND_URL, "/", timeout=180):
            show("前端启动失败,请查看错误日志")
            time.sleep(2)
            root.destroy()
            return 1

        show("服务已就绪,正在打开终端 ...")
        root.update()
        time.sleep(0.6)
        root.destroy()

        import webview
        webview.create_window(
            "DCF 投研终端",
            FRONTEND_URL,
            width=1440,
            height=900,
            min_size=(1100, 700),
            background_color="#0b0f14",
        )
        try:
            webview.start(debug=DEBUG, icon=ICO, gui="edgechromium")
        except Exception:
            # 若 edgechromium 不可用,回退默认 GUI(仍使用系统 WebView)
            webview.start(debug=DEBUG, icon=ICO)
    except Exception as e:
        show("启动失败: %s" % e)
        time.sleep(3)
        root.destroy()
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run_terminal())
