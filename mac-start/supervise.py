#!/usr/bin/env python3.12
"""Start Bread-terminal in a new session so a Desktop .app exit cannot kill it."""
from __future__ import annotations

import os
import sys
import time
import json
import socket
import subprocess
import urllib.request
import urllib.error
from pathlib import Path

ROOT = Path("/Users/cx/bread-terminal")
LOGDIR = ROOT / "logs"
BACKEND_LOG = LOGDIR / "backend.log"
FRONTEND_LOG = LOGDIR / "frontend.log"
LAUNCHER_LOG = LOGDIR / "launcher.log"
BACKEND_PIDFILE = LOGDIR / "backend.pid"
FRONTEND_PIDFILE = LOGDIR / "frontend.pid"
LOCKDIR = LOGDIR / "launcher.lockdir"
PY = ROOT / "backend" / ".venv" / "bin" / "python"
NODE = Path("/opt/homebrew/opt/node@22/bin/node")
NEXT_BIN = ROOT / "frontend" / "node_modules" / "next" / "dist" / "bin" / "next"
BACKEND_HOST = "127.0.0.1"
BACKEND_PORT = 8000
FRONTEND_HOST = "127.0.0.1"
FRONTEND_PORT = 3000
BACKEND_HEALTH = "http://127.0.0.1:8000/health"
PAGE_URL = "http://localhost:3000/"
ROOT_STR = str(ROOT)


def log(msg: str) -> None:
    LOGDIR.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y-%m-%d %H:%M:%S %Z")
    with LAUNCHER_LOG.open("a", encoding="utf-8") as fh:
        fh.write(f"[{ts}] {msg}\n")
        fh.flush()


def proc_args(pid: int) -> str:
    try:
        out = subprocess.check_output(["ps", "-p", str(pid), "-o", "args="], text=True)
    except subprocess.CalledProcessError:
        return ""
    return out.strip()


def proc_cwd(pid: int) -> str:
    try:
        out = subprocess.check_output(
            ["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        return ""
    for line in out.splitlines():
        if line.startswith("n"):
            return line[1:]
    return ""


def listener_pids(port: int) -> list[int]:
    try:
        out = subprocess.check_output(
            ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        return []
    pids = []
    for line in out.split():
        try:
            pids.append(int(line))
        except ValueError:
            pass
    # unique, stable order
    seen = []
    for pid in pids:
        if pid not in seen:
            seen.append(pid)
    return seen


def is_our_backend(pid: int) -> bool:
    args = proc_args(pid)
    cwd = proc_cwd(pid)
    if "uvicorn" not in args and "app.main:app" not in args:
        return False
    return cwd.startswith(str(ROOT / "backend")) or ROOT_STR + "/backend" in args or cwd.startswith(ROOT_STR)


def is_our_frontend(pid: int) -> bool:
    args = proc_args(pid)
    cwd = proc_cwd(pid)
    if "next" not in args.lower() and "next-server" not in args:
        return False
    return cwd.startswith(str(ROOT / "frontend")) or ROOT_STR + "/frontend" in args or cwd.startswith(ROOT_STR)


def http_get(url: str, timeout: float = 5.0) -> tuple[int, str]:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            return resp.status, body
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read().decode("utf-8", "replace")
        except Exception:
            body = ""
        return exc.code, body
    except Exception as exc:
        return 0, str(exc)


def backend_healthy() -> bool:
    code, body = http_get(BACKEND_HEALTH)
    return code == 200 and '"status":"ok"' in body and "Bread-terminal" in body


def frontend_healthy() -> bool:
    markers = ("Bread-terminal", "dcf-research", "Workbooks", "工作台", "Bread")
    # Try both localhost and 127.0.0.1; Next may bind IPv6 first.
    for url in (PAGE_URL, "http://127.0.0.1:3000/"):
        code, body = http_get(url)
        if code == 200 and any(marker in body for marker in markers):
            return True
    return False


def port_conflict(port: int, kind: str) -> str | None:
    pids = listener_pids(port)
    if not pids:
        return None
    ours = is_our_backend if kind == "backend" else is_our_frontend
    if all(ours(pid) for pid in pids):
        return None
    details = ", ".join(f"pid={pid} args={proc_args(pid)!r}" for pid in pids)
    return (
        f"端口 {port} 已被其他进程占用 ({details})。"
        f"未结束该进程。请关闭占用后重试。日志：{LAUNCHER_LOG}"
    )


def spawn_detached(cmd: list[str], cwd: Path, logfile: Path) -> int:
    """Start cmd in a new session so the Desktop app exiting cannot kill it."""
    env = os.environ.copy()
    env["PATH"] = "/opt/homebrew/opt/node@22/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
    env["BREAD_BACKEND_URL"] = "http://127.0.0.1:8000"
    env["NEXT_DIST_DIR"] = ".next"
    env["NEXT_TELEMETRY_DISABLED"] = "1"
    logfile.parent.mkdir(parents=True, exist_ok=True)
    fh = logfile.open("a", encoding="utf-8")
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=env,
        )
    finally:
        fh.close()
    return proc.pid


def ensure_backend() -> int:
    pids = listener_pids(BACKEND_PORT)
    if pids and all(is_our_backend(p) for p in pids) and backend_healthy():
        BACKEND_PIDFILE.write_text(str(pids[0]), encoding="utf-8")
        log(f"后端已在运行且健康，pid={pids[0]}")
        return pids[0]
    conflict = port_conflict(BACKEND_PORT, "backend")
    if conflict:
        raise RuntimeError(conflict)
    if not PY.is_file() or not os.access(PY, os.X_OK):
        raise RuntimeError(f"未找到后端虚拟环境：{PY}")
    log(f"正在启动后端 -> http://{BACKEND_HOST}:{BACKEND_PORT}")
    grandchild = spawn_detached(
        [str(PY), "-m", "uvicorn", "app.main:app", "--host", BACKEND_HOST, "--port", str(BACKEND_PORT)],
        ROOT / "backend",
        BACKEND_LOG,
    )
    BACKEND_PIDFILE.write_text(str(grandchild), encoding="utf-8")
    log(f"后端已启动 pid={grandchild}（独立会话），日志 {BACKEND_LOG}")
    return grandchild


def ensure_frontend() -> int:
    pids = listener_pids(FRONTEND_PORT)
    if pids and all(is_our_frontend(p) for p in pids) and frontend_healthy():
        FRONTEND_PIDFILE.write_text(str(pids[0]), encoding="utf-8")
        log(f"前端已在运行且健康，pid={pids[0]}")
        return pids[0]
    conflict = port_conflict(FRONTEND_PORT, "frontend")
    if conflict:
        raise RuntimeError(conflict)
    if not (ROOT / "frontend" / ".next" / "BUILD_ID").is_file():
        raise RuntimeError(f"未找到前端生产构建 {ROOT / 'frontend' / '.next' / 'BUILD_ID'}")
    if not NODE.is_file() or not os.access(NODE, os.X_OK):
        raise RuntimeError(f"未找到 Node: {NODE}")
    log(f"正在启动前端 -> {PAGE_URL} （代理到 http://127.0.0.1:8000）")
    grandchild = spawn_detached(
        [str(NODE), str(NEXT_BIN), "start", "-p", str(FRONTEND_PORT)],
        ROOT / "frontend",
        FRONTEND_LOG,
    )
    FRONTEND_PIDFILE.write_text(str(grandchild), encoding="utf-8")
    log(f"前端已启动 pid={grandchild}（独立会话），日志 {FRONTEND_LOG}")
    return grandchild


def wait_for(name: str, check, seconds: int) -> None:
    for _ in range(seconds):
        if check():
            log(
                f"{'后端' if name == 'backend' else '前端'}健康检查通过 "
                f"{BACKEND_HEALTH if name == 'backend' else PAGE_URL}"
            )
            return
        time.sleep(1)
    raise RuntimeError(
        f"{name} 在 {seconds}s 内未就绪。请查看 {LOGDIR}/{name}.log 与 {LAUNCHER_LOG}"
    )


def other_launcher_running() -> bool:
    me = os.getpid()
    try:
        out = subprocess.check_output(["pgrep", "-f", "/Users/cx/bread-terminal/mac-start/supervise.py"], text=True)
    except subprocess.CalledProcessError:
        return False
    for line in out.split():
        try:
            pid = int(line)
        except ValueError:
            continue
        if pid != me:
            return True
    return False


def acquire_lock() -> None:
    for _ in range(60):
        try:
            LOCKDIR.mkdir()
            return
        except FileExistsError:
            if not other_launcher_running():
                try:
                    LOCKDIR.rmdir()
                    log("已清除陈旧启动锁")
                    continue
                except OSError:
                    pass
            time.sleep(1)
    raise RuntimeError(
        f"启动锁占用过久：{LOCKDIR}。若没有其他启动器在运行，可删除该目录后重试。"
    )


def release_lock() -> None:
    try:
        LOCKDIR.rmdir()
    except FileNotFoundError:
        pass


def open_browser() -> None:
    log(f"打开浏览器 {PAGE_URL}")
    subprocess.check_call(["open", PAGE_URL])


def main() -> int:
    log("==== 启动器开始 ====")
    acquire_lock()
    try:
        be = ensure_backend()
        wait_for("backend", backend_healthy, 40)
        # Even a warm/repeated Desktop open requests a coalesced background update.
        try:
            req = urllib.request.Request("http://127.0.0.1:8000/api/storage-sector/refresh", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=3) as response:
                log("存储产业启动更新: " + response.read().decode("utf-8", "replace"))
        except Exception as exc:
            log(f"存储产业更新请求失败（不阻塞启动）: {exc}")
        try:
            req = urllib.request.Request("http://127.0.0.1:8000/api/workbooks/macro/public-refresh", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=3) as response:
                log("假设公开源启动更新: " + response.read().decode("utf-8", "replace"))
        except Exception as exc:
            log(f"假设公开源更新请求失败（不阻塞启动）: {exc}")
        try:
            req = urllib.request.Request("http://127.0.0.1:8000/api/bonds/refresh", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=3) as response:
                log("公司债券启动更新: " + response.read().decode("utf-8", "replace"))
        except Exception as exc:
            log(f"公司债券更新请求失败（不阻塞启动）: {exc}")
        fe = ensure_frontend()
        wait_for("frontend", frontend_healthy, 40)
        open_browser()
        log(f"==== 启动完成 backend_pid={be} frontend_pid={fe} ====")
        return 0
    except Exception as exc:
        log(f"ERROR: {exc}")
        log("启动失败，退出码 1")
        try:
            subprocess.call(
                [
                    "osascript",
                    "-e",
                    f'display dialog "面包启动失败。请查看日志：\\n{LAUNCHER_LOG}\\n{BACKEND_LOG}\\n{FRONTEND_LOG}" with title "面包" buttons {{"好"}} default button 1 giving up after 12',
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass
        return 1
    finally:
        release_lock()


if __name__ == "__main__":
    sys.exit(main())
