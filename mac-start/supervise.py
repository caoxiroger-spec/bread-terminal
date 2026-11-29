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
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGDIR = ROOT / "logs"
BACKEND_LOG = LOGDIR / "backend.log"
FRONTEND_LOG = LOGDIR / "frontend.log"
LAUNCHER_LOG = LOGDIR / "launcher.log"
BACKEND_PIDFILE = LOGDIR / "backend.pid"
FRONTEND_PIDFILE = LOGDIR / "frontend.pid"
LOCKDIR = LOGDIR / "launcher.lockdir"
NEXT_BIN = ROOT / "frontend" / "node_modules" / "next" / "dist" / "bin" / "next"
BACKEND_HOST = os.environ.get("BREAD_BACKEND_HOST", "127.0.0.1")
BACKEND_PORT = int(os.environ.get("BREAD_BACKEND_PORT", "8000"))
FRONTEND_HOST = os.environ.get("BREAD_FRONTEND_HOST", "0.0.0.0")
FRONTEND_PORT = int(os.environ.get("BREAD_FRONTEND_PORT", "3000"))
BACKEND_HEALTH = f"http://127.0.0.1:{BACKEND_PORT}/health"
PAGE_URL = f"http://localhost:{FRONTEND_PORT}/"
ROOT_STR = str(ROOT)
LOG_MAX_BYTES = 10 * 1024 * 1024
LOG_BACKUPS = 3



def resolve_python() -> Path:
    venv = ROOT / "backend" / ".venv" / "bin" / "python"
    if venv.is_file() and os.access(venv, os.X_OK):
        return venv
    for name in ("python3.12", "python3"):
        found = shutil.which(name)
        if found:
            return Path(found)
    raise RuntimeError("未找到可用的 Python 解释器（backend/.venv 或 python3）")


def _is_executable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def _nvm_node_binaries() -> list[Path]:
    root = Path.home() / ".nvm" / "versions" / "node"
    found = [path for path in root.glob("*/bin/node") if path.is_file()]

    def version_key(path: Path) -> tuple:
        name = path.parent.parent.name.lstrip("v")
        parts: list[tuple[int, int | str]] = []
        for part in name.replace("-", ".").split("."):
            try:
                parts.append((0, int(part)))
            except ValueError:
                parts.append((1, part))
        return tuple(parts)

    return sorted(found, key=version_key, reverse=True)


def resolve_node() -> Path:
    explicit = os.environ.get("BREAD_NODE_EXE", "").strip()
    if explicit:
        path = Path(explicit)
        if _is_executable(path):
            return path
    found = shutil.which("node")
    if found:
        return Path(found)
    candidates = [
        Path("/opt/homebrew/opt/node@22/bin/node"),
        Path("/opt/homebrew/bin/node"),
        Path("/usr/local/bin/node"),
        Path.home() / ".volta" / "bin" / "node",
        *_nvm_node_binaries(),
    ]
    for candidate in candidates:
        if _is_executable(candidate):
            return candidate
    raise RuntimeError("未找到 Node.js：请将 node 加入 PATH 后重试")


def runtime_path(env: dict[str, str] | None = None) -> str:
    """Keep the caller PATH; prepend discovered node/python directories."""
    current = (env or os.environ).get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin")
    parts: list[str] = []
    for exe in (resolve_python(),):
        parent = str(exe.parent)
        if parent not in parts:
            parts.append(parent)
    try:
        node_dir = str(resolve_node().parent)
        if node_dir not in parts:
            parts.append(node_dir)
    except RuntimeError:
        pass
    venv_bin = ROOT / "backend" / ".venv" / "bin"
    if venv_bin.is_dir() and str(venv_bin) not in parts:
        parts.append(str(venv_bin))
    return os.pathsep.join(parts + [current])


def rotate_log(path: Path) -> None:
    """Split a log when it exceeds 10MB and keep at most three rotated copies."""
    if not path.is_file() or path.stat().st_size <= LOG_MAX_BYTES:
        return
    oldest = path.with_name(f"{path.name}.{LOG_BACKUPS}")
    if oldest.exists():
        oldest.unlink()
    for index in range(LOG_BACKUPS, 1, -1):
        src = path.with_name(f"{path.name}.{index - 1}")
        dest = path.with_name(f"{path.name}.{index}")
        if src.exists():
            src.rename(dest)
    path.rename(path.with_name(f"{path.name}.1"))


def log(msg: str) -> None:
    LOGDIR.mkdir(parents=True, exist_ok=True)
    rotate_log(LAUNCHER_LOG)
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
    for url in (PAGE_URL, f"http://127.0.0.1:{FRONTEND_PORT}/"):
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
    env["PATH"] = runtime_path(env)
    env["BREAD_BACKEND_URL"] = f"http://127.0.0.1:{BACKEND_PORT}"
    env["NEXT_DIST_DIR"] = ".next"
    env["NEXT_TELEMETRY_DISABLED"] = "1"
    logfile.parent.mkdir(parents=True, exist_ok=True)
    rotate_log(logfile)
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
    python = resolve_python()
    log(f"正在启动后端 -> http://{BACKEND_HOST}:{BACKEND_PORT}")
    grandchild = spawn_detached(
        [str(python), "-m", "uvicorn", "app.main:app", "--host", BACKEND_HOST, "--port", str(BACKEND_PORT)],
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
    node = resolve_node()
    log(
        f"正在启动前端 -> {PAGE_URL} "
        f"（监听 {FRONTEND_HOST}:{FRONTEND_PORT}，代理到 127.0.0.1:{BACKEND_PORT}）"
    )
    grandchild = spawn_detached(
        [
            str(node),
            str(NEXT_BIN),
            "start",
            "-H",
            FRONTEND_HOST,
            "-p",
            str(FRONTEND_PORT),
        ],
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
        pattern = str(Path(__file__).resolve())
        out = subprocess.check_output(["pgrep", "-f", pattern], text=True)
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
        startup_posts = (
            (f"http://127.0.0.1:{BACKEND_PORT}/api/storage-sector/refresh", "存储产业"),
            (f"http://127.0.0.1:{BACKEND_PORT}/api/workbooks/macro/public-refresh", "假设公开源"),
            (f"http://127.0.0.1:{BACKEND_PORT}/api/bonds/refresh", "公司债券"),
        )
        for url, label in startup_posts:
            try:
                req = urllib.request.Request(
                    url,
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=3) as response:
                    body = response.read().decode("utf-8", "replace")
                    log(f"{label}启动更新: {body}")
            except Exception as exc:
                log(f"{label}更新请求失败（不阻塞启动）: {exc}")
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
                    (
                        "display dialog \"面包启动失败。请查看日志：\n"
                        f"{LAUNCHER_LOG}\n{BACKEND_LOG}\n{FRONTEND_LOG}\""
                        ' with title "面包" buttons {"好"} default button 1 '
                        "giving up after 12"
                    ),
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
