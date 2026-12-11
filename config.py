"""Central settings for Veronica. Import from here; do not duplicate paths or model names."""

from pathlib import Path

MODEL_PRIMARY = "qwen2.5-coder:7b"
MODEL_SECONDARY = "deepseek-r1:7b"

HOME_DIR = Path("C:/Users/patri")

SCAN_DIRS = [
    HOME_DIR / "Desktop",
    HOME_DIR / "Documents",
    HOME_DIR / "Downloads",
    HOME_DIR / "Pictures",
    HOME_DIR / "Videos",
    HOME_DIR / "Music",
    HOME_DIR / "OneDrive",
    HOME_DIR,
]

APP_MAP = {
    "chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "google chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "spotify": str(HOME_DIR / r"AppData\Roaming\Spotify\Spotify.exe"),
    "notepad": "notepad.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "vscode": str(
        HOME_DIR / r"AppData\Local\Programs\Microsoft VS Code\Code.exe"
    ),
    "vs code": str(
        HOME_DIR / r"AppData\Local\Programs\Microsoft VS Code\Code.exe"
    ),
    "visual studio code": str(
        HOME_DIR / r"AppData\Local\Programs\Microsoft VS Code\Code.exe"
    ),
    "terminal": "wt.exe",
    "windows terminal": "wt.exe",
    "task manager": "taskmgr.exe",
    "taskmgr": "taskmgr.exe",
}

SAFE_DELETE = True
