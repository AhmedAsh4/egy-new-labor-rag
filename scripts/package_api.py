"""Stage the Static Web App's managed API into one folder, and check it fits the Free plan.

    python -m scripts.package_api --model-dir models/multilingual-e5-small --out build/api

SWA deploys only the API folder, so ``api/function_app.py`` goes in with the parts of ``src/``
it imports, the chunk files (the BM25 index is built from them at cold start), the e5 model
pruned to the slim tokenizer's vocabulary (scripts/prune_model.py: 118 -> 66 MB, same vectors)
and its Python packages in ``.python_packages/lib/site-packages``. The deploy workflow then
points ``api_location`` at the output with ``skip_api_build``, so Oryx installs nothing more.

Why: the Free plan allows 250 MB per environment for the whole app. Installed the usual way
(pip resolving everything, the full model), the API came to 318 MB. Two changes bring it under:
the pruned model, and installing onnxruntime and tokenizers without their unused dependencies
(sympy, huggingface_hub, ... ~50 MB; api/requirements-nodeps.txt). The script fails above
:data:`LIMIT_MB`.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMIT_MB = 250  # SWA Free: app size per environment
SRC = [
    "src/abstain.py",
    "src/corpus.py",
    "src/hybrid.py",
    "src/lexical.py",
    "src/onnx_embedder.py",
    "src/vector_index.py",
    "src/agent/__init__.py",
    "src/agent/citations.py",
    "src/cloud/__init__.py",
    "src/cloud/aad.py",
    "src/cloud/answer.py",
    "src/cloud/llm.py",
    "src/cloud/ratelimit.py",
    "src/cloud/search.py",
    "src/cloud/service.py",
    "src/cloud/store.py",
    "src/cloud/telemetry.py",
]
API = ["api/function_app.py", "api/host.json", "api/requirements.txt", "api/requirements-nodeps.txt"]
SITE_PACKAGES = ".python_packages/lib/site-packages"  # where the Functions Python worker looks
PLATFORM = ["--only-binary=:all:", "--platform", "manylinux2014_x86_64", "--platform", "manylinux_2_28_x86_64", "--python-version", "3.11", "--implementation", "cp"]
DATA = ["data/files/chunks.json", "data/files/chunks_12_2003.json"]


def size_mb(path: Path) -> float:
    if path.is_file():
        return path.stat().st_size / 1e6
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1e6


def stage(out: Path, model_dir: Path) -> None:
    from src.onnx_embedder import SLIM_FILE

    if out.exists():
        shutil.rmtree(out)
    for rel in SRC:
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, out / rel)
    for rel in API:
        shutil.copy2(ROOT / rel, out / Path(rel).name)
    (out / "data").mkdir()
    for rel in DATA:
        shutil.copy2(ROOT / rel, out / "data" / Path(rel).name)
    slim = model_dir / SLIM_FILE
    if slim.exists() and "pruned_from" in json.loads(slim.read_text(encoding="utf-8")):
        shutil.copytree(model_dir, out / "model", ignore=shutil.ignore_patterns("tokenizer.json", "*.md"))
    else:
        from scripts.prune_model import prune

        prune(model_dir, out / "model")


def install_deps(out: Path) -> None:
    """The API's packages for Linux CPython 3.11, whatever machine runs this."""
    target = out / SITE_PACKAGES
    pip = [sys.executable, "-m", "pip", "install", "-q", "--target", str(target), *PLATFORM]
    subprocess.run([*pip, "-r", str(out / "requirements.txt")], check=True)
    subprocess.run([*pip, "--no-deps", "-r", str(out / "requirements-nodeps.txt")], check=True)
    for junk in target.rglob("__pycache__"):
        shutil.rmtree(junk, ignore_errors=True)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, default=ROOT / "build/api")
    p.add_argument("--web", type=Path, default=ROOT / "web/dist", help="the built site, counted towards the limit")
    p.add_argument("--no-deps", action="store_true", help="stage only the code, data and model")
    args = p.parse_args()

    stage(args.out, args.model_dir)
    parts = {"api code + data": size_mb(args.out) - size_mb(args.out / "model"), "e5 model (pruned)": size_mb(args.out / "model")}
    if not args.no_deps:
        install_deps(args.out)
        parts["python packages (py3.11)"] = size_mb(args.out / SITE_PACKAGES)
    parts["web"] = size_mb(args.web) if args.web.exists() else 0.0
    total = sum(parts.values())
    for k, v in parts.items():
        print(f"{k:28} {v:7.1f} MB")
    print(f"{'total':28} {total:7.1f} MB of {LIMIT_MB} MB")
    if total > LIMIT_MB:
        print("Over the SWA Free limit: switch query embeddings to the Gemini fallback (docs/azure/plan.md).")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
