"""Bread-terminal desktop entry point. Never builds or kills pre-existing services."""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
import uuid

APP_NAME = "Bread-terminal"
APP_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
PROJECT = APP_DIR.parent
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HTTP = build_opener(ProxyHandler({}))
LOG = logging.getLogger("bread")


def find_node():
    candidates = [os.environ.get("BREAD_NODE_EXE"), shutil.which("node.exe"), shutil.which("node")]
    candidates.append(str(Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe"))
    runtimes = Path(os.environ.get("LOCALAPPDATA", "")) / "OpenAI/Codex/runtimes"
    candidates.extend(str(p) for p in runtimes.glob("**/node.exe"))
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and Path(candidate).name.lower() in ("node", "node.exe"):
            return str(Path(candidate).resolve())
    raise RuntimeError("Node.js not found. Set BREAD_NODE_EXE to node.exe.")


def local_url(value):
    parts = urlsplit(value)
    if parts.scheme != "http" or parts.hostname != "127.0.0.1" or not parts.port:
        raise ValueError("Use an explicit http://127.0.0.1:PORT URL.")
    if parts.path not in ("", "/") or parts.query or parts.fragment or parts.username:
        raise ValueError("Expected a loopback origin without a path or credentials.")
    return value.rstrip("/")


def fetch(url, timeout=4):
    try:
        with HTTP.open(Request(url, headers={"Cache-Control": "no-cache"}), timeout=timeout) as response:
            if response.status != 200 or response.geturl() != url:
                raise RuntimeError(f"Unexpected HTTP response: {url} -> {response.status} {response.geturl()}")
            return response.read(), response.headers
    except HTTPError as error:
        raise RuntimeError(f"HTTP {error.code} for {url}") from error


def json_response(url):
    body, headers = fetch(url)
    if "application/json" not in headers.get("Content-Type", "").lower():
        raise RuntimeError(f"Expected JSON: {url}")
    return json.loads(body), headers


def check_backend(url, instance=None):
    payload, headers = json_response(local_url(url) + "/health")
    identity = next((payload.get(key) for key in ("service", "app", "name", "app_name") if payload.get(key) == APP_NAME), None)
    if payload.get("status") != "ok" or identity != APP_NAME:
        raise RuntimeError(f"Not a healthy {APP_NAME} backend: {url}/health ({payload!r})")
    actual_instance = headers.get("X-Bread-Instance")
    if instance and actual_instance != instance:
        raise RuntimeError(f"Backend instance mismatch at {url}")
    return actual_instance


class RootAssets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.assets = set()
        self.in_title = False
        self.title = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self.in_title = True
        ref = attrs.get("src") if tag == "script" else attrs.get("href") if tag == "link" else None
        if ref and urlsplit(ref).path.endswith((".css", ".js")):
            self.assets.add(ref)

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data


def check_frontend(frontend, backend, instance=None, dist=None):
    frontend, backend = local_url(frontend), local_url(backend)
    check_backend(backend, instance)
    body, headers = fetch(frontend + "/")
    if "text/html" not in headers.get("Content-Type", "").lower():
        raise RuntimeError("Frontend root did not return HTML.")
    document = RootAssets()
    document.feed(body.decode("utf-8"))
    if APP_NAME.lower() not in document.title.lower():
        raise RuntimeError(f"Wrong frontend title: {document.title!r}")
    kinds = {urlsplit(ref).path.rsplit(".", 1)[-1] for ref in document.assets}
    if not {"css", "js"}.issubset(kinds):
        raise RuntimeError("Root must reference both CSS and JavaScript assets.")
    checked = []
    for ref in sorted(document.assets):
        asset_url = urljoin(frontend + "/", ref)
        parts = urlsplit(asset_url)
        if (parts.scheme, parts.netloc) != (urlsplit(frontend).scheme, urlsplit(frontend).netloc):
            raise RuntimeError(f"Unexpected external root asset: {asset_url}")
        content, asset_headers = fetch(asset_url)
        mime = asset_headers.get("Content-Type", "").lower()
        suffix = parts.path.rsplit(".", 1)[-1]
        if not content or (suffix == "css" and "text/css" not in mime) or (suffix == "js" and not any(t in mime for t in ("javascript", "ecmascript"))):
            raise RuntimeError(f"Invalid {suffix} asset: {asset_url} ({mime})")
        if dist is not None and parts.path.startswith("/_next/static/"):
            local = (Path(dist) / parts.path.removeprefix("/_next/")).resolve()
            if not local.is_relative_to(Path(dist).resolve()) or not local.is_file():
                raise RuntimeError(f"Asset is not in the current build: {parts.path}")
            if hashlib.sha256(content).digest() != hashlib.sha256(local.read_bytes()).digest():
                raise RuntimeError(f"Stale asset does not match current build: {parts.path}")
        checked.append(parts.path)
    direct_instance, _ = json_response(backend + "/api/system/launcher-instance")
    proxied_instance, _ = json_response(frontend + "/api/system/launcher-instance")
    if direct_instance != proxied_instance:
        raise RuntimeError("Same-origin API proxy returned a different backend instance.")
    if instance and direct_instance.get("instance_id") != instance:
        raise RuntimeError("Backend instance mismatch at launcher-instance endpoint.")
    return {"status": "ok", "app": APP_NAME, "frontend": frontend, "backend": backend, "assets": checked}


def free_port(preferred, attempts=100):
    for port in range(preferred, min(preferred + attempts, 65536)):
        with socket.socket() as probe:
            if os.name == "nt":
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                probe.bind(("127.0.0.1", port))
                return port
            except OSError:
                LOG.info("Port %s is occupied; leaving its owner untouched", port)
    raise RuntimeError(f"No free loopback port near {preferred}")


class BuildLock:
    """Shared while serving; exclusive while building. OS releases on process exit."""
    def __init__(self, project, exclusive=False, mode="production"):
        self.path = Path(project) / "launcher" / f".{mode}-build.lock"
        self.exclusive = exclusive
        self.file = None

    def __enter__(self):
        self.file = self.path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt
                from ctypes import wintypes
                class Overlapped(ctypes.Structure):
                    _fields_ = [("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t), ("Offset", wintypes.DWORD), ("OffsetHigh", wintypes.DWORD), ("hEvent", wintypes.HANDLE)]
                self.overlapped = Overlapped()
                api = ctypes.WinDLL("kernel32", use_last_error=True)
                api.LockFileEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(Overlapped)]
                if not api.LockFileEx(msvcrt.get_osfhandle(self.file.fileno()), 1 | (2 if self.exclusive else 0), 0, 1, 0, ctypes.byref(self.overlapped)):
                    raise OSError(ctypes.get_last_error(), "Build/serve lock is in use")
            else:
                import fcntl
                fcntl.flock(self.file, (fcntl.LOCK_EX if self.exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        except OSError as error:
            self.file.close()
            raise RuntimeError("A build or production server is active. Close it before rebuilding; no process was stopped.") from error
        return self

    def __exit__(self, *_):
        self.file.close()


class OwnedProcesses:
    def __init__(self, log_dir):
        self.log_dir = Path(log_dir)
        self.processes = []
        self.handles = []
        self.job = None
        if os.name == "nt":
            from ctypes import wintypes
            class Basic(ctypes.Structure):
                _fields_ = [("ProcessTime", ctypes.c_int64), ("JobTime", ctypes.c_int64), ("Flags", wintypes.DWORD), ("MinWorkingSet", ctypes.c_size_t), ("MaxWorkingSet", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]
            class Limits(ctypes.Structure):
                _fields_ = [("Basic", Basic), ("Io", ctypes.c_uint64 * 6), ("ProcessMemory", ctypes.c_size_t), ("JobMemory", ctypes.c_size_t), ("PeakProcessMemory", ctypes.c_size_t), ("PeakJobMemory", ctypes.c_size_t)]
            self.api = ctypes.WinDLL("kernel32", use_last_error=True)
            self.api.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
            self.api.CreateJobObjectW.restype = wintypes.HANDLE
            self.api.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            self.api.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            self.api.CloseHandle.argtypes = [wintypes.HANDLE]
            self.job = self.api.CreateJobObjectW(None, None)
            limits = Limits()
            limits.Basic.Flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not self.job or not self.api.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                if self.job:
                    self.api.CloseHandle(self.job)
                raise RuntimeError("Cannot create a Windows job for safe child-process cleanup.")

    def start(self, name, command, cwd, env):
        log_path = self.log_dir / f"{name}.log"
        log_file = log_path.open("ab", buffering=0)
        self.handles.append(log_file)
        LOG.info("Starting %s: %s (log: %s)", name, command, log_path)
        proc = subprocess.Popen(command, cwd=cwd, env=env, stdout=log_file, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        self.processes.append((name, proc))
        if self.job and not self.api.AssignProcessToJobObject(self.job, int(proc._handle)):
            proc.terminate()
            proc.wait(timeout=10)
            raise RuntimeError(f"Cannot track owned {name} process in the Windows job.")
        return proc

    def close(self):
        if self.job:
            self.api.CloseHandle(self.job)
            self.job = None
        for name, proc in reversed(self.processes):
            if proc.poll() is None:
                LOG.info("Stopping owned %s PID %s", name, proc.pid)
                proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        for handle in self.handles:
            handle.close()


def wait_ready(check, proc, timeout, status=lambda _: None):
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Service PID {proc.pid} exited with code {proc.returncode}; see its log.")
        try:
            return check()
        except Exception as error:
            if str(error) != last_error:
                last_error = str(error)
                LOG.info("Waiting: %s", error)
            status("Starting services...")
            time.sleep(0.5)
    raise RuntimeError(f"Startup timed out: {last_error}")


class Session:
    def __init__(self, args, log_dir):
        self.args = args
        self.project = Path(args.project).resolve()
        self.log_dir = Path(log_dir)
        self.owned = OwnedProcesses(log_dir)
        self.stack = contextlib.ExitStack()
        self.dist = self.project / "frontend" / (".next-dev" if args.dev else ".next-bread")
        self.report = None

    def start(self, status=lambda _: None):
        if not self.args.dev:
            self.stack.enter_context(BuildLock(self.project))
            if not (self.dist / "BUILD_ID").is_file():
                raise RuntimeError("Missing .next-bread production build. Run scripts/build_bread_desktop.ps1 -Frontend after closing production servers.")
        if self.args.reuse:
            self.report = check_frontend(self.args.frontend_url, self.args.backend_url, dist=None if self.args.dev else self.dist)
            LOG.info("Reusing explicitly requested, verified services; they will not be stopped on exit")
            return self.report
        backend_dir = self.project / "backend"
        python = backend_dir / ".venv/Scripts/python.exe"
        if not python.is_file():
            raise RuntimeError(f"Backend Python missing: {python}")
        node = find_node()
        cli = self.project / "frontend/node_modules/next/dist/bin/next"
        if not cli.is_file():
            raise RuntimeError(f"Next CLI missing: {cli}")
        backend_port = free_port(self.args.backend_port)
        frontend_port = free_port(self.args.frontend_port)
        if backend_port == frontend_port:
            frontend_port = free_port(frontend_port + 1)
        backend = f"http://127.0.0.1:{backend_port}"
        frontend = f"http://127.0.0.1:{frontend_port}"
        instance = uuid.uuid4().hex
        env = dict(os.environ, BREAD_INSTANCE_ID=instance, BREAD_PROJECT_ROOT=str(self.project), PYTHONUNBUFFERED="1")
        env["APP_NAME"] = APP_NAME
        env["APP_ENV"] = "production"
        env["DEBUG"] = "false"
        env["SEED_DEMO_DATA"] = "false"
        env["DATABASE_URL"] = f"sqlite:///{(backend_dir / 'bread_terminal.db').as_posix()}"
        status(f"Starting backend on {backend_port}...")
        backend_proc = self.owned.start("backend", [str(python), "-m", "uvicorn", "bread_backend:app", "--app-dir", str(self.project / "launcher"), "--host", "127.0.0.1", "--port", str(backend_port)], backend_dir, env)
        env.update(NEXT_DIST_DIR=self.dist.name, BREAD_BACKEND_URL=backend, NEXT_PUBLIC_API_URL="/api", NODE_ENV="development" if self.args.dev else "production")
        env["PATH"] = str(Path(node).parent) + os.pathsep + env.get("PATH", "")
        status(f"Starting frontend on {frontend_port}...")
        frontend_proc = self.owned.start("frontend", [node, str(cli), "dev" if self.args.dev else "start", "--hostname", "127.0.0.1", "--port", str(frontend_port)], self.project / "frontend", env)
        wait_ready(lambda: check_backend(backend, instance), backend_proc, self.args.timeout, status)
        self.report = wait_ready(lambda: check_frontend(frontend, backend, instance, None if self.args.dev else self.dist), frontend_proc, self.args.timeout, status)
        self.report.update(log_dir=str(self.log_dir), pids={name: proc.pid for name, proc in self.owned.processes})
        (self.project / "launcher/last-session.json").write_text(json.dumps(self.report, indent=2), encoding="utf-8")
        LOG.info("Ready: %s", self.report)
        return self.report

    def close(self):
        self.owned.close()
        self.stack.close()


def gui(session, args):
    import tkinter as tk
    from tkinter import messagebox
    import queue
    events = queue.Queue()
    done = threading.Event()
    cancelled = threading.Event()
    root = tk.Tk()
    root.title(APP_NAME)
    root.geometry("460x240")
    root.resizable(False, False)
    root.configure(bg="#ffffff")
    icon = session.project / "launcher/bread.ico"
    root.iconbitmap(str(icon))
    png = tk.PhotoImage(file=str(session.project / "launcher/bread-icon.png"))
    thumbnail = png.subsample(max(1, png.width() // 96))
    tk.Label(root, image=thumbnail, bg="#ffffff").pack(pady=(12, 0))
    tk.Label(root, text=APP_NAME, bg="#ffffff", fg="#242424", font=("Segoe UI", 17, "bold")).pack()
    label = tk.Label(root, text="Starting...", bg="#ffffff", fg="#555555", font=("Segoe UI", 10))
    label.pack(pady=10)

    def update_status(message):
        if cancelled.is_set():
            raise RuntimeError("Launch cancelled.")
        events.put(("status", message))

    def worker():
        try:
            session.start(update_status)
            events.put(("ready", None))
        except Exception as error:
            LOG.exception("Startup failed")
            events.put(("error", str(error)))
        finally:
            done.set()

    result = {"ready": False}

    def poll():
        while not events.empty():
            kind, message = events.get_nowait()
            if kind == "status":
                label.config(text=message)
            elif kind == "ready":
                result["ready"] = not cancelled.is_set()
                root.destroy()
                return
            else:
                if not cancelled.is_set():
                    messagebox.showerror(APP_NAME, f"{message}\n\nLogs: {session.log_dir}", parent=root)
                root.destroy()
                return
        root.after(100, poll)

    def cancel():
        cancelled.set()
        label.config(text="Cancelling...")

    root.protocol("WM_DELETE_WINDOW", cancel)
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    root.after(100, poll)
    root.mainloop()
    done.wait()
    if not result["ready"]:
        return 1
    import webview
    webview.create_window(APP_NAME, session.report["frontend"], width=1440, height=900, min_size=(1000, 650), background_color="#ffffff")
    try:
        webview.start(debug=args.debug, icon=str(icon), gui="edgechromium")
    except Exception:
        webview.start(debug=args.debug, icon=str(icon))
    return 0


def parser():
    result = argparse.ArgumentParser(description=APP_NAME)
    mode = result.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Validate existing services, start/stop nothing")
    mode.add_argument("--smoke", action="store_true", help="Start, HTTP-check, then stop owned services without a GUI")
    result.add_argument("--reuse", action="store_true", help="Reuse only explicitly supplied, fully verified URLs")
    result.add_argument("--dev", action="store_true", help="Use .next-dev instead of .next-bread")
    result.add_argument("--project", default=str(PROJECT))
    result.add_argument("--backend-port", type=int, default=8000)
    result.add_argument("--frontend-port", type=int, default=3001)
    result.add_argument("--backend-url", default="http://127.0.0.1:8000")
    result.add_argument("--frontend-url", default="http://127.0.0.1:3001")
    result.add_argument("--timeout", type=float, default=180)
    result.add_argument("--debug", action="store_true")
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}"
    log_dir = Path(args.project).resolve() / "launcher/logs" / stamp
    log_dir.mkdir(parents=True, exist_ok=True)
    handlers = [logging.FileHandler(log_dir / "launcher.log", encoding="utf-8")]
    if sys.stdout is not None:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)
    session = None
    try:
        if not 1 <= args.backend_port <= 65535 or not 1 <= args.frontend_port <= 65535 or args.timeout <= 0:
            raise ValueError("Ports must be 1..65535 and timeout must be positive.")
        if args.check:
            dist = None if args.dev else Path(args.project) / "frontend/.next-bread"
            report = check_frontend(args.frontend_url, args.backend_url, dist=dist)
        else:
            session = Session(args, log_dir)
            if not args.smoke:
                return gui(session, args)
            report = session.start()
        (log_dir / "check.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        LOG.info("CHECK PASSED: %s", json.dumps(report))
        return 0
    except KeyboardInterrupt:
        LOG.warning("Interrupted; shutting down owned processes")
        return 130
    except Exception as error:
        LOG.exception("Bread-terminal failed")
        if not args.check and not args.smoke:
            from tkinter import messagebox
            messagebox.showerror(APP_NAME, f"{error}\n\nLogs: {log_dir}")
        return 1
    finally:
        if session:
            session.close()


if __name__ == "__main__":
    raise SystemExit(main())
