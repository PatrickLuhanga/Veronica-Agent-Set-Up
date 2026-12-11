"""File system tools: search, list, open, delete. Safe to call from a REPL without the agent."""

from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta

import config


def _human_size(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024.0:
            return f"{num:.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} PB"


def _scan_dir_paths() -> list[str]:
    return [str(p) for p in config.SCAN_DIRS if p.exists()]


def _skip_walk_dir(dirname: str) -> bool:
    if dirname.startswith("."):
        return True
    if dirname in ("System Volume Information", "$Recycle.Bin"):
        return True
    return False


def _walk_prune_dirnames(dirnames: list[str]) -> None:
    dirnames[:] = [d for d in dirnames if not _skip_walk_dir(d)]


def find_file(filename: str) -> list[str]:
    """Search SCAN_DIRS for paths whose basename contains filename (case-insensitive)."""
    if not filename.strip():
        return []
    needle = filename.lower()
    matches: list[str] = []
    for root in _scan_dir_paths():
        for dirpath, dirnames, filenames in os.walk(root):
            _walk_prune_dirnames(dirnames)
            for name in filenames:
                if needle in name.lower():
                    matches.append(os.path.join(dirpath, name))
    return sorted(set(matches))


def _normalize_extension(filetype: str) -> str:
    ft = filetype.strip().lower()
    if not ft.startswith("."):
        ft = "." + ft
    return ft


def _time_window_for_hint(time_hint: str) -> tuple[float, float]:
    """Return (start_ts, end_ts) for mtime filtering; end exclusive in logic below."""
    now = datetime.now()
    today = date.today()
    hint = time_hint.strip().lower()

    if hint == "this morning":
        start = datetime.combine(today, time.min)
        noon = datetime.combine(today, time(12, 0))
        end = min(now, noon)
        return start.timestamp(), end.timestamp()

    if hint == "last night":
        y = today - timedelta(days=1)
        start = datetime.combine(y, time(18, 0))
        end = datetime.combine(today, time(9, 0))
        return start.timestamp(), end.timestamp()

    if hint == "yesterday":
        y = today - timedelta(days=1)
        start = datetime.combine(y, time.min)
        end = datetime.combine(today, time.min)
        return start.timestamp(), end.timestamp()

    if hint == "last week":
        start = (now - timedelta(days=7)).timestamp()
        return start, now.timestamp()

    raise ValueError(
        f"Unknown time_hint {time_hint!r}. Use: 'last night', 'this morning', 'yesterday', 'last week'."
    )


def find_recent_file(filetype: str, time_hint: str) -> list[str]:
    """Files with given extension modified within the window for time_hint."""
    ext = _normalize_extension(filetype)
    start_ts, end_ts = _time_window_for_hint(time_hint)
    matches: list[str] = []
    for root in _scan_dir_paths():
        for dirpath, dirnames, filenames in os.walk(root):
            _walk_prune_dirnames(dirnames)
            for name in filenames:
                if not name.lower().endswith(ext):
                    continue
                fp = os.path.join(dirpath, name)
                try:
                    mt = os.path.getmtime(fp)
                except OSError:
                    continue
                if start_ts <= mt <= end_ts:
                    matches.append(fp)
    return matches


def _file_kind(path: str) -> str:
    if os.path.isdir(path):
        return "folder"
    _, ext = os.path.splitext(path)
    return ext.upper().lstrip(".") or "file"


def _dir_total_size(dirpath: str) -> int:
    total = 0
    for dp, dns, fns in os.walk(dirpath):
        _walk_prune_dirnames(dns)
        for fn in fns:
            fp = os.path.join(dp, fn)
            try:
                total += os.path.getsize(fp)
            except OSError:
                pass
    return total


def list_directory(path: str) -> str:
    """List folder contents with sizes, types, modified dates; total count and folder size."""
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isdir(path):
        return f"Not a directory or missing: {path}"

    try:
        names = sorted(os.listdir(path))
    except OSError as e:
        return f"Cannot list directory: {e}"

    lines: list[str] = [f"Contents of {path}:", ""]
    total_bytes = 0
    for name in names:
        fp = os.path.join(path, name)
        try:
            st = os.stat(fp)
        except OSError as e:
            lines.append(f"  {name}  (inaccessible: {e})")
            continue
        mtime = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
        if os.path.isdir(fp):
            size_b = _dir_total_size(fp)
            kind = "folder"
        else:
            size_b = st.st_size
            kind = _file_kind(fp)
        total_bytes += size_b
        lines.append(
            f"  {name}  |  {_human_size(float(size_b))}  |  {kind}  |  modified {mtime}"
        )

    lines.append("")
    lines.append(f"Total items: {len(names)}")
    lines.append(f"Folder size (recursive): {_human_size(float(total_bytes))}")
    return "\n".join(lines)


def find_and_open(filename_or_hint: str) -> str:
    """Find matches; if one, open it; if many, prompt to choose; then os.startfile."""
    matches = find_file(filename_or_hint)
    if not matches:
        return f"No file found matching {filename_or_hint!r}."

    if len(matches) == 1:
        os.startfile(matches[0])  # type: ignore[attr-defined]
        return f"Opened: {matches[0]}"

    print("Multiple matches:")
    for i, fp in enumerate(matches, start=1):
        print(f"  {i}. {fp}")
    raw = input("Enter number to open (or blank to cancel): ").strip()
    if not raw:
        return "Cancelled."
    try:
        idx = int(raw)
    except ValueError:
        return "Invalid choice."
    if idx < 1 or idx > len(matches):
        return "Out of range."
    chosen = matches[idx - 1]
    os.startfile(chosen)  # type: ignore[attr-defined]
    return f"Opened: {chosen}"


def delete_file(path: str) -> str:
    """Show path and size; confirm y/n unless SAFE_DELETE is False."""
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(path):
        return f"Not a file or does not exist: {path}"

    try:
        size = os.path.getsize(path)
    except OSError as e:
        return f"Cannot read file: {e}"

    print(
        f"Delete file:\n  Path: {path}\n  Size: {_human_size(float(size))}\n"
        f"Are you sure you want to delete {os.path.basename(path)}? (y/n)"
    )
    if config.SAFE_DELETE:
        if input().strip().lower() != "y":
            return "Cancelled."
    try:
        os.remove(path)
    except OSError as e:
        return f"Delete failed: {e}"
    return f"Deleted: {path}"
