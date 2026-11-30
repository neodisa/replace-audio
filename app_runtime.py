"""Locate packaged tools without depending on the user's shell or Homebrew."""
from pathlib import Path
import os
import shutil
import subprocess
import sys

VERSION = "1.0.0"
TOOLS = ("ffmpeg", "ffprobe", "rubberband")


def tool_path(name: str) -> str:
    filename = name + (".exe" if os.name == "nt" else "")
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    candidates = [root / "bin" / filename]
    if not getattr(sys, "frozen", False):
        candidates.append(root / "packaging" / "native" / "bin" / filename)
    for path in candidates:
        if path.is_file():
            return str(path)
    # Packaged releases must never silently use a machine's installed tools.
    if not getattr(sys, "frozen", False):
        installed = shutil.which(name)
        if installed:
            return installed
    raise FileNotFoundError(f"Не найден {filename}. Распакуйте архив программы полностью.")


def process_options() -> dict:
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def worker_command(folder: Path, log: Path) -> list[str]:
    args = ["--process", str(folder), "--log", str(log)]
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    return [sys.executable, str(Path(__file__).with_name("app.py")), *args]


def log_directory() -> Path:
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Logs"
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    else:
        base = Path.home() / ".local" / "state"
    path = base / "ReplaceAudio"
    path.mkdir(parents=True, exist_ok=True)
    return path


def open_folder(path: Path) -> None:
    if os.name == "nt":
        os.startfile(str(path))
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])
