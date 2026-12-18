"""Lightweight in-process diagnostics for the Render web worker.

This monitor makes no network requests and never calls Gemini or Tavily.
It cannot restart a stopped process; it only performs safe housekeeping while
the worker is alive.
"""
from __future__ import annotations

import gc
import logging
import os
import threading
import time
from datetime import datetime, timezone

_LOG = logging.getLogger("self_monitor")
_LOCK = threading.Lock()
_STATE = {
    "started_at": time.time(),
    "last_check": None,
    "checks": 0,
    "last_gc_collected": 0,
    "memory_rss_mb": None,
    "memory_limit_mb": None,
    "memory_action": "none",
    "last_error": None,
}
_THREAD = None


def _read_memory_mb() -> tuple[float | None, float | None]:
    """Return process RSS and container memory limit when Linux exposes them."""
    rss_mb = None
    try:
        with open("/proc/self/status", "r", encoding="ascii") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    rss_mb = int(line.split()[1]) / 1024.0
                    break
    except (OSError, ValueError, IndexError):
        pass

    limit_mb = None
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            with open(path, "r", encoding="ascii") as handle:
                raw = handle.read().strip()
            if raw and raw != "max":
                value = int(raw)
                # Some cgroup v1 hosts report a huge sentinel for unlimited memory.
                if 0 < value < 2**60:
                    limit_mb = value / (1024.0 * 1024.0)
                    break
        except (OSError, ValueError):
            continue
    return rss_mb, limit_mb


def run_check() -> dict:
    """Perform one local-only health check and conservative memory cleanup."""
    rss_mb, limit_mb = _read_memory_mb()
    collected = 0
    action = "none"

    # Only trigger cleanup when a real cgroup limit is discoverable and RSS
    # exceeds 82% of it. Never kill requests, clear caches, or restart workers.
    if rss_mb is not None and limit_mb is not None and rss_mb >= limit_mb * 0.82:
        collected = gc.collect()
        action = "garbage_collection"
        _LOG.warning(
            "Self-monitor detected high memory use: rss=%.1fMB limit=%.1fMB; gc_collected=%s",
            rss_mb, limit_mb, collected,
        )

    now = datetime.now(timezone.utc).isoformat()
    with _LOCK:
        _STATE.update({
            "last_check": now,
            "checks": _STATE["checks"] + 1,
            "last_gc_collected": collected,
            "memory_rss_mb": round(rss_mb, 1) if rss_mb is not None else None,
            "memory_limit_mb": round(limit_mb, 1) if limit_mb is not None else None,
            "memory_action": action,
            "last_error": None,
        })
        return dict(_STATE)


def get_monitor_status() -> dict:
    """Return a small JSON-safe snapshot for the health endpoint."""
    with _LOCK:
        snapshot = dict(_STATE)
    snapshot["uptime_seconds"] = max(0, int(time.time() - snapshot["started_at"]))
    return snapshot


def _monitor_loop(interval: int) -> None:
    while True:
        try:
            run_check()
        except Exception as exc:  # keep the watchdog thread alive after a diagnostic failure
            _LOG.exception("Self-monitor check failed")
            with _LOCK:
                _STATE["last_error"] = type(exc).__name__
        time.sleep(interval)


def start_self_monitor() -> None:
    """Start one daemon monitor per Gunicorn worker process."""
    global _THREAD
    if _THREAD is not None and _THREAD.is_alive():
        return
    raw_interval = os.getenv("SELF_MONITOR_INTERVAL_SECONDS", "180")
    try:
        interval = max(60, min(3600, int(raw_interval)))
    except (TypeError, ValueError):
        interval = 180

    _THREAD = threading.Thread(
        target=_monitor_loop,
        args=(interval,),
        name="lamine-self-monitor",
        daemon=True,
    )
    _THREAD.start()
    _LOG.info("Self-monitor started; interval=%s seconds; network_checks=disabled", interval)
