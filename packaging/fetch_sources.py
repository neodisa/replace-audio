"""Download only versioned upstream sources and verify their committed SHA-256."""
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent


def main():
    cache = ROOT / "cache"
    cache.mkdir(exist_ok=True)
    for item in json.loads((ROOT / "sources.json").read_text()):
        path = cache / item["file"]
        if not path.exists():
            with urlopen(item["url"], timeout=120) as response:
                path.write_bytes(response.read())
        if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            raise RuntimeError(f"Checksum mismatch: {path}; remove this file and retry")
        print(f"Verified {path.name}")


if __name__ == "__main__":
    main()
