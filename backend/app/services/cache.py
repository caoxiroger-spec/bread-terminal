"""统一缓存层:内存(进程内 TTL)+ 磁盘(持久化)+ Redis(可选)。

背景:
  桌面应用(exe)本地通常没有 Redis,而原缓存仅依赖 Redis。
  Redis 不可用时缓存静默失效,每次请求都直连外部数据源
  (Yahoo / 腾讯 / 社交源),导致面板每次加载都很慢。

本模块在 Redis 之外提供:
  1. 内存缓存(进程内,最快,进程重启失效)
  2. 磁盘缓存(backend/.cache,重启 exe 后仍然有效)
  3. Redis(如可用,仍会使用)

读取顺序:内存 -> Redis -> 磁盘;写入同时落到三者。
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

import redis

from app.config import settings


def _cache_directory() -> str:
    return str(settings.cache_dir())

# 测试环境可关闭磁盘缓存,避免用例间互相污染: DCF_CACHE_DISK=0
_DISK_ENABLED = os.environ.get("DCF_CACHE_DISK", "1") != "0"

if _DISK_ENABLED:
    try:
        os.makedirs(_cache_directory(), exist_ok=True)
    except Exception:
        _DISK_ENABLED = False

# 内存缓存: key -> (expire_ts, value)
_mem: Dict[str, Tuple[float, Any]] = {}
_lock = threading.Lock()

# 单 key 锁:避免缓存失效瞬间同一 key 被并发重复请求(缓存击穿)
_key_locks: Dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()

# Redis 客户端(懒加载;失败后 60 秒再探测一次,不是永久熔断)
_REDIS_RETRY_SECONDS = 60
_client: Optional[redis.Redis] = None
_redis_checked_at: float = 0.0


def get_client() -> Optional[redis.Redis]:
    global _client, _redis_checked_at
    if _client is not None:
        return _client
    now = time.monotonic()
    if _redis_checked_at and now - _redis_checked_at < _REDIS_RETRY_SECONDS:
        return None
    try:
        # 短超时:Redis 不可用时快速降级,避免每次请求挂起数秒
        c = redis.Redis.from_url(
            settings.redis_cache_url,
            decode_responses=True,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
        )
        c.ping()
        _client = c
    except Exception:
        _client = None
    _redis_checked_at = now
    return _client


# Stable alias so tests can exercise the real probe when get_client is stubbed.
_get_client_impl = get_client


def _file_path(key: str) -> str:
    return os.path.join(_cache_directory(), hashlib.md5(key.encode("utf-8")).hexdigest() + ".json")


def _disk_get(key: str) -> Optional[Tuple[float, Any]]:
    """返回 (expire_ts, value);不存在或已过期返回 None。"""
    if not _DISK_ENABLED:
        return None
    try:
        path = _file_path(key)
        if not os.path.exists(path):
            return None
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        expire = float(payload.get("expire", 0))
        if expire < time.time():
            try:
                os.remove(path)
            except Exception:
                pass
            return None
        return expire, payload.get("value")
    except Exception:
        return None


def _disk_set(key: str, value: Any, ttl: int) -> None:
    if not _DISK_ENABLED:
        return
    try:
        payload = {"key": key, "expire": time.time() + ttl, "value": value}
        path = _file_path(key)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass


def get(key: str) -> Optional[Any]:
    # 1) 内存
    with _lock:
        hit = _mem.get(key)
        if hit is not None:
            expire, value = hit
            if expire >= time.time():
                return value
            _mem.pop(key, None)

    # 2) Redis
    c = get_client()
    if c is not None:
        try:
            raw = c.get(key)
            if raw is not None:
                value = json.loads(raw)
                ttl_left = 60
                try:
                    t = c.ttl(key)
                    if t and t > 0:
                        ttl_left = int(t)
                except Exception:
                    pass
                with _lock:
                    _mem[key] = (time.time() + ttl_left, value)
                return value
        except Exception:
            pass

    # 3) 磁盘
    disk = _disk_get(key)
    if disk is not None:
        expire, value = disk
        with _lock:
            _mem[key] = (expire, value)
        return value
    return None


def set(key: str, value: Any, ttl: int) -> None:
    with _lock:
        _mem[key] = (time.time() + ttl, value)
    _disk_set(key, value, ttl)
    c = get_client()
    if c is not None:
        try:
            c.set(key, json.dumps(value), ex=ttl)
        except Exception:
            pass


def delete(key: str) -> None:
    with _lock:
        _mem.pop(key, None)
    if _DISK_ENABLED:
        try:
            os.remove(_file_path(key))
        except Exception:
            pass
    c = get_client()
    if c is not None:
        try:
            c.delete(key)
        except Exception:
            pass


def _key_lock(key: str) -> threading.Lock:
    with _locks_guard:
        lk = _key_locks.get(key)
        if lk is None:
            lk = threading.Lock()
            _key_locks[key] = lk
        return lk


def get_or_set(key: str, ttl: int, fetch: Callable[[], Any]) -> Any:
    """缓存命中直接返回,否则调用 fetch 获取并写入缓存。

    同一 key 的并发请求只放行一个去 fetch,避免缓存击穿时
    重复请求外部数据源(尤其在冷启动/TTL 到期瞬间)。
    """
    hit = get(key)
    if hit is not None:
        return hit
    with _key_lock(key):
        hit = get(key)
        if hit is not None:
            return hit
        value = fetch()
        if value is not None:
            set(key, value, ttl)
        return value


def cached(prefix: str, ttl: int):
    """装饰器:缓存 provider 调用结果。"""

    def deco(func: Callable):
        def wrapper(*args, **kwargs):
            cache_key = f"{prefix}:{func.__name__}:{args}:{kwargs}"
            return get_or_set(cache_key, ttl, lambda: func(*args, **kwargs))

        return wrapper

    return deco
