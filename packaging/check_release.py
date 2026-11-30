"""Relocate the archive and run it without Python/Homebrew/FFmpeg on PATH."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

archive = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix="replace-audio-release-") as temp:
    destination = Path(temp) / "Программа с пробелами"
    destination.mkdir()
    if sys.platform == "darwin":
        subprocess.run(["ditto", "-x", "-k", str(archive), str(destination)], check=True)
        exe = destination / "Replace Audio.app" / "Contents" / "MacOS" / "Replace Audio"
    else:
        with zipfile.ZipFile(archive) as z:
            z.extractall(destination)
        exe = destination / "Replace Audio" / "Replace Audio.exe"
    env = dict(os.environ)
    env["PATH"] = str(Path(env.get("SystemRoot", "C:/Windows")) / "System32") if os.name == "nt" else "/usr/bin:/bin"
    for key in ("PYTHONHOME", "PYTHONPATH", "DYLD_LIBRARY_PATH", "DYLD_FALLBACK_LIBRARY_PATH"):
        env.pop(key, None)
    report = Path(temp) / "report.json"
    result = subprocess.run([str(exe), "--self-test", str(report)], cwd=temp, env=env, timeout=300)
    if not report.exists():
        raise RuntimeError(f"App did not create its smoke-test report; exit {result.returncode}")
    data = json.loads(report.read_text(encoding="utf-8"))
    print(json.dumps(data, ensure_ascii=False, indent=2))
    assert result.returncode == 0 and data["ok"], data
