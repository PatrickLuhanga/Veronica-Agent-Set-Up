"""Launch applications via config.APP_MAP or by executable name."""

from __future__ import annotations

import os
import subprocess

import config


def _is_probably_full_path(path: str) -> bool:
    if path.startswith("\\\\"):
        return True
    return len(path) >= 3 and path[1] == ":" and path[2] in "/\\"


def open_app(app_name: str) -> str:
    """
    Look up app_name in config.APP_MAP (case-insensitive keys).
    
    If found, launch with subprocess.Popen. If not found, try launching the string as a command.
    """
    raw = (app_name or "").strip()
    if not raw:
        return "No application name provided."

    key_lower = raw.lower()
    exe_path: str | None = None
    for key, path in config.APP_MAP.items():
        if key.lower() == key_lower:
            exe_path = path
            break

    if exe_path is None:
        try:
            subprocess.Popen(
                [raw],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
            )
            return f"Started {raw!r} (not in APP_MAP; invoked by name)."
        except OSError as e:
            known = ", ".join(sorted({k for k in config.APP_MAP.keys()}))
            return (
                f"Could not start {raw!r}: {e}\n"
                f"No case-insensitive APP_MAP entry. Try one of: {known}"
            )

    if _is_probably_full_path(exe_path) and not os.path.isfile(exe_path):
        return (
            f"Configured path does not exist: {exe_path!r}. "
            "Install the app or update config.APP_MAP."
        )

    try:
        subprocess.Popen(
            [exe_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
    except OSError as e:
        return f"Failed to launch {exe_path!r}: {e}"

    return f"Launched {raw!r} ({exe_path})."
