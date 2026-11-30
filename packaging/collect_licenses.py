"""Retain license/notice files from the actual installed Python distributions."""
from importlib.metadata import distribution
from pathlib import Path
import shutil

output = Path(__file__).resolve().parent / "native" / "licenses" / "python"
for name in ("numpy", "scipy", "soundfile", "cffi", "pycparser", "pyinstaller"):
    dist = distribution(name)
    target = output / f"{dist.metadata['Name']}-{dist.version}"
    target.mkdir(parents=True, exist_ok=True)
    (target / "METADATA.txt").write_text(dist.read_text("METADATA") or "", encoding="utf-8")
    for file in dist.files or []:
        if any(word in str(file).lower() for word in ("license", "copying", "notice")):
            src = Path(dist.locate_file(file))
            if src.is_file():
                dest = target / str(file).replace("..", "_")
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
