"""multilingual-e5-small query embeddings on the CPU with ONNX Runtime (no PyTorch).

The retrieval service uses the same 8-bit ONNX export the browser loads
(Xenova/multilingual-e5-small), so its query vectors live in the same space as
web/public/search-dense.json, and a phone no longer has to download the
model. Needs ``onnxruntime`` and ``tokenizers`` (requirements-retrieval.txt) and
a model directory holding:

    tokenizer.json
    onnx/model_quantized.onnx      (or model.onnx)

The ``model-fetch`` job in compose.yaml downloads them (~118 MB). Pooling is the
mean of the last hidden state over real tokens, then L2 normalisation, as
sentence-transformers and Transformers.js do for E5.

Memory: the full XLM-R tokenizer (250k pieces) costs ~280 MB of RAM in the
``tokenizers`` library, more than the model. ``build_slim_tokenizer`` (run by
the model-fetch job) keeps only pieces made of Arabic, Latin and punctuation
characters (~113k) with their original ids, and :class:`SlimUnigram` segments
with them in Python (~30 MB). A Unigram lattice only holds pieces that occur in
the input, so for text in those scripts the ids are identical to the full
tokenizer's; the normaliser and pre-tokeniser are the library's own.
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

import json
import re

import numpy as np

MAX_TOKENS = 512
SLIM_FILE = "tokenizer.slim.json"
SLIM_FORMAT = 1
# Characters a kept piece may contain: ASCII, Latin-1, Arabic (+ supplement, extended, presentation forms),
# general punctuation, and the Metaspace marker.
SLIM_CHARS = re.compile("^[\u0020-\u007e\u00a0-\u00ff\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff\u2000-\u206f\u2581]+$")
UNK_PENALTY = 10.0  # as tokenizers' Unigram: an unknown character scores min_score - 10
MODEL_FILES = ("onnx/model_quantized.onnx", "onnx/model.onnx", "model_quantized.onnx", "model.onnx")


class ModelMissing(FileNotFoundError):
    pass


def find_model(model_dir: str | Path) -> tuple[Path, Path]:
    d = Path(model_dir)
    tok = d / "tokenizer.json"
    onnx = next((d / f for f in MODEL_FILES if (d / f).exists()), None)
    # The slim tokenizer alone is enough: the serverless API ships it without the 17 MB tokenizer.json.
    if not (tok.exists() or (d / SLIM_FILE).exists()) or onnx is None:
        raise ModelMissing(f"No tokenizer.json and ONNX model in {d} (run the model-fetch job)")
    return tok, onnx


def build_slim_tokenizer(tokenizer_json: str | Path, out: str | Path) -> int:
    """Write the pruned Unigram tokenizer next to the model; returns the number of pieces kept."""
    d = json.loads(Path(tokenizer_json).read_text(encoding="utf-8"))
    m = d["model"]
    if m.get("type") != "Unigram":
        raise ValueError(f"expected a Unigram tokenizer, got {m.get('type')}")
    vocab = m["vocab"]
    special = {t["content"] for t in d.get("added_tokens", [])}
    pieces = {p: [i, s] for i, (p, s) in enumerate(vocab) if p not in special and SLIM_CHARS.match(p)}
    shell = {k: d.get(k) for k in ("version", "normalizer", "pre_tokenizer")}
    shell["model"] = {"type": "WordLevel", "vocab": {"<unk>": 0}, "unk_token": "<unk>"}
    ids = {t["content"]: t["id"] for t in d.get("added_tokens", [])}
    slim = {
        "format": SLIM_FORMAT,
        "shell": shell,
        "unk_id": m.get("unk_id", 3),
        "unk_score": min(s for _, s in vocab) - UNK_PENALTY,
        "bos_id": ids.get("<s>", 0),
        "eos_id": ids.get("</s>", 2),
        "pieces": pieces,
    }
    Path(out).write_text(json.dumps(slim, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(pieces)


class SlimUnigram:
    """XLM-R Unigram segmentation over a pruned vocabulary; same ids as ``tokenizers`` for in-scope text."""

    def __init__(self, path: str | Path) -> None:
        from tokenizers import Tokenizer

        d = json.loads(Path(path).read_text(encoding="utf-8"))
        if d.get("format") != SLIM_FORMAT:
            raise ValueError(f"unsupported slim tokenizer format {d.get('format')}")
        shell = Tokenizer.from_str(json.dumps(d["shell"]))
        self.normalizer, self.pre_tokenizer = shell.normalizer, shell.pre_tokenizer
        self.unk_id, self.unk_score = d["unk_id"], d["unk_score"]
        self.bos_id, self.eos_id = d["bos_id"], d["eos_id"]
        self.ids = {p: v[0] for p, v in d["pieces"].items()}
        self.scores = {p: v[1] for p, v in d["pieces"].items()}
        self.max_len = max(map(len, self.ids))

    def encode(self, text: str, add_special_tokens: bool = True) -> list[int]:
        norm = self.normalizer.normalize_str(text) if self.normalizer else text
        words = [w for w, _ in self.pre_tokenizer.pre_tokenize_str(norm)] if self.pre_tokenizer else [norm]
        out = [i for w in words for i in self._viterbi(w)]
        return [self.bos_id, *out, self.eos_id] if add_special_tokens else out

    def _viterbi(self, w: str) -> list[int]:
        n = len(w)
        best = [float("-inf")] * (n + 1)
        back: list[tuple[int, int]] = [(0, 0)] * (n + 1)  # (start, id)
        best[0] = 0.0
        for i in range(n):
            if best[i] == float("-inf"):
                continue
            single = False
            for j in range(i + 1, min(n, i + self.max_len) + 1):
                piece = w[i:j]
                pid = self.ids.get(piece)
                if pid is None:
                    continue
                single |= j == i + 1
                score = best[i] + self.scores[piece]
                if score > best[j]:  # strict: the first (shortest) candidate keeps ties, as tokenizers does
                    best[j], back[j] = score, (i, pid)
            if not single:
                score = best[i] + self.unk_score
                if score > best[i + 1]:
                    best[i + 1], back[i + 1] = score, (i, self.unk_id)
        ids: list[int] = []
        j = n
        while j > 0:
            i, pid = back[j]
            if not (pid == self.unk_id and ids and ids[-1] == self.unk_id):  # fuse runs of unknowns
                ids.append(pid)
            j = i
        return ids[::-1]


class OnnxE5Embedder:
    def __init__(self, model_dir: str | Path, prefix: str = "query: ", threads: int = 1) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        tok_path, onnx_path = find_model(model_dir)
        slim = Path(model_dir) / SLIM_FILE
        if slim.exists():
            self.tokenizer = SlimUnigram(slim)
            self._encode = self.tokenizer.encode
        else:
            self.tokenizer = Tokenizer.from_file(str(tok_path))
            self._encode = lambda text, add_special_tokens=True: self.tokenizer.encode(text, add_special_tokens=add_special_tokens).ids
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads  # one small VM core; also keeps RAM down
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(onnx_path), sess_options=opts, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}
        self.prefix = prefix
        self.model = str(onnx_path)

    def token_ids(self, text: str, add_special_tokens: bool = True) -> list[int]:
        return self._encode(text, add_special_tokens)

    def _ids(self, text: str) -> list[int]:
        # Truncated by hand (the truncation API differs across tokenizers versions); keeps the closing </s>.
        ids = self._encode(text)
        return ids if len(ids) <= MAX_TOKENS else ids[: MAX_TOKENS - 1] + ids[-1:]

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        rows = [self._ids(self.prefix + t) for t in texts]
        n = max(len(r) for r in rows)
        ids = np.zeros((len(rows), n), dtype=np.int64)
        mask = np.zeros((len(rows), n), dtype=np.int64)
        for i, r in enumerate(rows):
            ids[i, : len(r)] = r
            mask[i, : len(r)] = 1
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        hidden = self.session.run(None, feed)[0]  # (batch, tokens, dims)
        m = mask[..., None].astype(np.float32)
        pooled = (hidden * m).sum(axis=1) / np.maximum(m.sum(axis=1), 1e-9)
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        return (pooled / np.maximum(norms, 1e-12)).astype(np.float32)
