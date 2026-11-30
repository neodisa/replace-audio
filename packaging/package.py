"""Package archives without losing macOS symlinks; include exact native sources."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app_runtime import VERSION


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--platform", required=True, choices=["windows-x64", "macos-arm64", "macos-x64"])
    args = parser.parse_args()
    output = ROOT / "dist" / "release"
    output.mkdir(parents=True, exist_ok=True)
    stem = f"Replace-Audio-{VERSION}-{args.platform}"
    archive = output / f"{stem}.zip"
    if args.platform.startswith("macos"):
        subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent",
                        str(ROOT / "dist" / "Replace Audio.app"), str(archive)], check=True)
    else:
        shutil.make_archive(str(output / stem), "zip", ROOT / "dist", "Replace Audio")
    sources = output / f"Replace-Audio-{VERSION}-native-sources.zip"
    with zipfile.ZipFile(sources, "w", zipfile.ZIP_DEFLATED) as z:
        for item in json.loads((ROOT / "packaging" / "sources.json").read_text()):
            z.write(ROOT / "packaging" / "cache" / item["file"], item["file"])
        for name in ("sources.json", "build-native.sh", "fetch_sources.py"):
            z.write(ROOT / "packaging" / name, name)
    for path in (archive, sources):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        path.with_suffix(path.suffix + ".sha256").write_text(f"{digest}  {path.name}\n")
    print(archive)


if __name__ == "__main__":
    main()
