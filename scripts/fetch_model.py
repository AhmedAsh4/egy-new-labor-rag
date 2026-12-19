"""Download the 8-bit ONNX multilingual-e5-small (the browser's copy) for the retrieval service.

    python -m scripts.fetch_model                 # into $E5_MODEL_DIR or /models/multilingual-e5-small

Fetches tokenizer.json (~17 MB) and onnx/model_quantized.onnx (~118 MB) from
Hugging Face (Xenova/multilingual-e5-small; E5_REVISION pins a commit). Files that
are already there with the right size are kept. Then it writes
tokenizer.slim.json, the Arabic/Latin subset of the tokenizer that cuts the
retrieval service's RAM by ~250 MB (src/onnx_embedder.py). Set E5_SHA256_ONNX /
E5_SHA256_TOKENIZER to also check the hashes (DEPLOY.md lists the expected values).
"""

from __future__ import annotations

import hashlib
import os
import sys
import urllib.request
from pathlib import Path

from src.onnx_embedder import SLIM_FILE, build_slim_tokenizer

REPO = "Xenova/multilingual-e5-small"
REVISION = os.environ.get("E5_REVISION", "main")
BASE = os.environ.get("E5_BASE_URL", f"https://huggingface.co/{REPO}/resolve/{REVISION}/")
FILES = {"tokenizer.json": "E5_SHA256_TOKENIZER", "onnx/model_quantized.onnx": "E5_SHA256_ONNX"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch(name: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(BASE + name, timeout=60) as r:
        size = int(r.headers.get("Content-Length") or 0)
        if dest.exists() and size and dest.stat().st_size == size:
            print(f"{name}: already there ({size / 1e6:.0f} MB)")
            return
        done = 0
        with tmp.open("wb") as f:
            for block in iter(lambda: r.read(1 << 20), b""):
                f.write(block)
                done += len(block)
                print(f"\r{name}: {done / 1e6:.0f} MB", end="", flush=True)
    print()
    tmp.replace(dest)


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("E5_MODEL_DIR", "/models/multilingual-e5-small"))
    for name, env in FILES.items():
        fetch(name, out / name)
        want = os.environ.get(env)
        got = sha256(out / name)
        print(f"{name}: sha256 {got}")
        if want and want != got:
            (out / name).unlink()
            print(f"{name}: expected sha256 {want}; deleted the file", file=sys.stderr)
            return 1
    kept = build_slim_tokenizer(out / "tokenizer.json", out / SLIM_FILE)
    print(f"{SLIM_FILE}: {kept} pieces")
    print(f"Model ready in {out}. Restart the retrieval service: docker compose restart retrieval")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
