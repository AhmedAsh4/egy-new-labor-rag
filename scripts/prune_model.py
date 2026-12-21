"""Shrink the 8-bit e5 model to the slim tokenizer's vocabulary: 118 MB -> about 66 MB.

    python -m scripts.prune_model models/multilingual-e5-small build/e5-pruned

Most of multilingual-e5-small is its word-embedding table: 250,037 rows of 384 bytes, one per
XLM-R piece. The slim tokenizer (src/onnx_embedder.py) already keeps only the ~113k pieces made
of Arabic, Latin and punctuation characters, so the other rows can never be looked up. This
script drops them and renumbers the kept pieces, so the Static Web App fits in the Free plan's
250 MB.

Nothing else changes: the kept rows, their quantization scale and every other weight are copied
as they are, and the special tokens (<s> 0, <pad> 1, </s> 2, <unk> 3) keep their ids. Vectors for
in-scope text are therefore identical to the full model's; ``--check`` confirms it.

Needs the ``onnx`` package (build time only; the API runs the result with onnxruntime).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from src.onnx_embedder import SLIM_FILE, build_slim_tokenizer, find_model

EMBEDDING = "embeddings.word_embeddings.weight_quantized"
CHECK_TEXTS = [
    "query: ما مدة الإجازة السنوية التي يستحقها العامل؟",
    "query: How many days of annual leave does a worker get?",
    "passage: مادة (١٢٤) يستحق العامل إجازة سنوية بأجر كامل لا تقل مدتها عن خمسة عشر يومًا",
    "query: العامل اتفصل من غير إنذار، ليه حق في تعويض؟ 25% overtime",
]


def prune(model_dir: Path, out_dir: Path) -> tuple[int, int]:
    import onnx
    from onnx import numpy_helper

    tok, onnx_path = find_model(model_dir)
    slim_path = model_dir / SLIM_FILE
    if not slim_path.exists():  # build it next to the output, leaving the input folder untouched
        out_dir.mkdir(parents=True, exist_ok=True)
        slim_path = out_dir / SLIM_FILE
        build_slim_tokenizer(tok, slim_path)
    slim = json.loads(slim_path.read_text(encoding="utf-8"))
    if "pruned_from" in slim:
        raise ValueError(f"{model_dir} is already pruned")
    tok_json = json.loads(tok.read_text(encoding="utf-8")) if tok.exists() else {"added_tokens": []}
    special = sorted({t["id"] for t in tok_json.get("added_tokens", [])} | {slim["bos_id"], slim["eos_id"], slim["unk_id"], 0, 1, 2, 3})
    keep = sorted(set(special) | {v[0] for v in slim["pieces"].values()})
    if keep[:4] != [0, 1, 2, 3]:
        raise ValueError("expected the special tokens at ids 0-3")
    new_id = {old: new for new, old in enumerate(keep)}

    model = onnx.load(str(onnx_path))
    init = next((i for i in model.graph.initializer if i.name == EMBEDDING), None)
    if init is None:
        raise ValueError(f"{EMBEDDING} not found: not the 8-bit multilingual-e5-small export?")
    table = numpy_helper.to_array(init)
    pruned = numpy_helper.from_array(np.ascontiguousarray(table[keep]), EMBEDDING)
    init.CopyFrom(pruned)

    (out_dir / "onnx").mkdir(parents=True, exist_ok=True)
    onnx.save(model, str(out_dir / "onnx" / onnx_path.name))
    slim["pieces"] = {p: [new_id[v[0]], v[1]] for p, v in slim["pieces"].items()}
    slim["unk_id"], slim["bos_id"], slim["eos_id"] = new_id[slim["unk_id"]], new_id[slim["bos_id"]], new_id[slim["eos_id"]]
    slim["pruned_from"] = len(table)
    (out_dir / SLIM_FILE).write_text(json.dumps(slim, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(table), len(keep)


def check(full_dir: Path, pruned_dir: Path) -> float:
    """Smallest cosine between the full and pruned models' vectors on a few mixed texts."""
    from src.onnx_embedder import OnnxE5Embedder

    full, small = OnnxE5Embedder(full_dir, prefix=""), OnnxE5Embedder(pruned_dir, prefix="")
    return min(float(np.dot(full.embed([t])[0], small.embed([t])[0])) for t in CHECK_TEXTS)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("model_dir", type=Path)
    p.add_argument("out_dir", type=Path)
    p.add_argument("--check", action="store_true", help="compare vectors with the full model")
    args = p.parse_args()
    before, after = prune(args.model_dir, args.out_dir)
    size = sum(f.stat().st_size for f in args.out_dir.rglob("*") if f.is_file()) / 1e6
    print(f"vocabulary {before} -> {after} rows; {args.out_dir} is {size:.1f} MB")
    if args.check:
        worst = check(args.model_dir, args.out_dir)
        print(f"lowest cosine to the full model: {worst:.6f}")
        if worst < 0.9999:
            raise SystemExit("pruned vectors differ from the full model's")


if __name__ == "__main__":
    main()
