"""System monitoring and management (psutil, Windows). Some calls need Administrator."""

from __future__ import annotations

import ctypes
import os
import platform
import subprocess
from typing import Any

import psutil
from ctypes import wintypes

import config

_CRITICAL_NAMES = frozenset(
    name.lower() for name in ("System", "smss.exe", "csrss.exe", "wininit.exe", "lsass.exe")
)


def _human_size(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024.0:
            return f"{num:.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} PB"


def get_system_info() -> str:
    """RAM, CPU, disk C:, and OS snapshot."""
    vm = psutil.virtual_memory()
    cpu = psutil.cpu_percent(interval=0.5)
    disk = psutil.disk_usage("C:\\")
    lines = [
        "System snapshot",
        f"  OS: {platform.system()} {platform.release()} ({platform.machine()})",
        f"  RAM: total {_human_size(vm.total)} | used {_human_size(vm.used)} | free {_human_size(vm.available)} ({100 - vm.percent:.1f}% free)",
        f"  CPU usage: {cpu:.1f}%",
        f"  Disk C:: total {_human_size(disk.total)} | used {_human_size(disk.used)} | free {_human_size(disk.free)}",
    ]
    return "\n".join(lines)


def analyze_storage(path: str) -> list[tuple[str, int]]:
    """
    Walk path; return top 10 largest files by size (path, bytes), descending.
    Permission errors are skipped silently.
    """
    root = os.path.abspath(path)
    sizes: list[tuple[str, int]] = []
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for name in filenames:
                fp = os.path.join(dirpath, name)
                try:
                    sizes.append((fp, os.path.getsize(fp)))
                except (OSError, PermissionError):
                    continue
    except (OSError, PermissionError):
        return []
    sizes.sort(key=lambda x: x[1], reverse=True)
    return sizes[:10]


def _proc_row(p: psutil.Process) -> tuple[str, int, float, float] | None:
    try:
        with p.oneshot():
            name = p.name()
            pid = p.pid
            rss = p.memory_info().rss
            cpu = p.cpu_percent(interval=None)
        return (name, pid, rss / (1024 * 1024), cpu)
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return None


def get_memory_hogs() -> str:
    """Top 10 processes by RAM (RSS)."""
    rows: list[tuple[str, int, float, float]] = []
    for p in psutil.process_iter():
        row = _proc_row(p)
        if row:
            rows.append(row)
    rows.sort(key=lambda x: x[2], reverse=True)
    top = rows[:10]
    lines = ["Top processes by RAM (MB):", "  name | PID | RAM(MB) | CPU%"]
    for name, pid, mb, cpu in top:
        lines.append(f"  {name} | {pid} | {mb:.1f} | {cpu:.1f}")
    return "\n".join(lines)


def list_processes() -> str:
    """All running processes sorted by RAM usage."""
    rows: list[tuple[str, int, float, float]] = []
    for p in psutil.process_iter():
        row = _proc_row(p)
        if row:
            rows.append(row)
    rows.sort(key=lambda x: x[2], reverse=True)
    lines = [f"Processes ({len(rows)}), by RAM:", "  name | PID | RAM(MB) | CPU%"]
    for name, pid, mb, cpu in rows:
        lines.append(f"  {name} | {pid} | {mb:.1f} | {cpu:.1f}")
    return "\n".join(lines)


def _is_critical_process(name: str) -> bool:
    base = os.path.basename(name).lower()
    return name.lower() in _CRITICAL_NAMES or base in _CRITICAL_NAMES


def kill_process(name_or_pid: str | int) -> str:
    """Terminate a process after confirmation; refuses critical system processes."""
    target: psutil.Process | None = None
    if isinstance(name_or_pid, int) or (
        isinstance(name_or_pid, str) and name_or_pid.isdigit()
    ):
        pid = int(name_or_pid)
        try:
            target = psutil.Process(pid)
        except psutil.NoSuchProcess:
            return f"No process with PID {pid}."
    else:
        if not isinstance(name_or_pid, str):
            return "Invalid process identifier."
        needle = name_or_pid.lower()
        matches: list[psutil.Process] = []
        for p in psutil.process_iter(["pid", "name"]):
            try:
                n = (p.info.get("name") or "").lower()
                if needle in n or n == needle:
                    matches.append(p)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        if not matches:
            return f"No process matching '{name_or_pid}'."
        matches.sort(
            key=lambda pr: pr.memory_info().rss
            if pr.is_running()
            else 0,
            reverse=True,
        )
        target = matches[0]

    assert target is not None
    try:
        tname = target.name()
        tid = target.pid
        trss = target.memory_info().rss
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return "Process ended or access denied."

    if _is_critical_process(tname):
        return f"Refusing to terminate critical process: {tname} (PID {tid})"

    print(
        f"Process: {tname} (PID: {tid}), RAM ~ {_human_size(float(trss))}\n"
        f"Are you sure you want to kill {tname} (PID: {tid})? (y/n)"
    )
    if input().strip().lower() != "y":
        return "Cancelled."

    try:
        target.terminate()
        target.wait(timeout=3)
    except psutil.TimeoutExpired:
        try:
            target.kill()
        except psutil.Error as e:
            return f"Failed to kill process: {e}"
    except psutil.Error as e:
        return f"Failed to terminate process: {e}"
    return f"Terminated {tname} (PID {tid})."


def flush_standby_memory() -> str:
    """Trim working sets via EmptyWorkingSet; requires Administrator on Windows."""
    try:
        is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        is_admin = False
    if not is_admin:
        return (
            "Error: Administrator privileges are required for flush_standby_memory. "
            "Run Veronica as Administrator."
        )

    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    PROCESS_SET_QUOTA = 0x0100
    access = PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_SET_QUOTA

    OpenProcess = kernel32.OpenProcess
    OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    OpenProcess.restype = wintypes.HANDLE

    EmptyWorkingSet = psapi.EmptyWorkingSet
    EmptyWorkingSet.argtypes = [wintypes.HANDLE]
    EmptyWorkingSet.restype = wintypes.BOOL

    CloseHandle = kernel32.CloseHandle

    before = psutil.virtual_memory().available
    ok = 0
    err = 0
    for proc in psutil.process_iter(["pid"]):
        pid = proc.info.get("pid")
        if pid is None:
            continue
        h = OpenProcess(access, False, pid)
        if not h:
            err += 1
            continue
        try:
            if EmptyWorkingSet(h):
                ok += 1
        finally:
            CloseHandle(h)

    after = psutil.virtual_memory().available
    freed = after - before
    return (
        f"EmptyWorkingSet pass complete. Handles trimmed: ~{ok} (open failures ~{err}).\n"
        f"Available RAM before: {_human_size(float(before))}, after: {_human_size(float(after))} "
        f"(delta {_human_size(float(freed))})."
    )


def analyze_storage_pretty(path: str) -> str:
    """Human-readable top 10 for agent/users."""
    items = analyze_storage(path)
    if not items:
        return f"No files could be read under {path!r} (empty or no permission)."
    lines = [f"Top {len(items)} largest files under {path}:"]
    for fp, sz in items:
        lines.append(f"  {_human_size(float(sz))}  {fp}")
    return "\n".join(lines)



