"""OnnxE5Embedder against a tiny hand-built ONNX model and word-level tokenizer."""

import numpy as np
import pytest

pytest.importorskip("onnxruntime")
pytest.importorskip("tokenizers")
onnx = pytest.importorskip("onnx")

from onnx import TensorProto, helper, numpy_helper  # noqa: E402
from tokenizers import Tokenizer, models, pre_tokenizers  # noqa: E402

from src.onnx_embedder import ModelMissing, OnnxE5Embedder, find_model  # noqa: E402

VOCAB = {"[UNK]": 0, "query:": 1, "leave": 2, "wage": 3, "days": 4}
DIMS = 4


def write_model(d, token_type_ids=False):
    """Embedding lookup: hidden[b, t] = TABLE[input_ids[b, t]] (attention_mask is an unused input)."""
    table = np.eye(len(VOCAB), DIMS, dtype=np.float32) + 0.01
    inputs = [
        helper.make_tensor_value_info("input_ids", TensorProto.INT64, ["b", "t"]),
        helper.make_tensor_value_info("attention_mask", TensorProto.INT64, ["b", "t"]),
    ]
    if token_type_ids:
        inputs.append(helper.make_tensor_value_info("token_type_ids", TensorProto.INT64, ["b", "t"]))
    graph = helper.make_graph(
        [helper.make_node("Gather", ["table", "input_ids"], ["last_hidden_state"], axis=0)],
        "tiny",
        inputs,
        [helper.make_tensor_value_info("last_hidden_state", TensorProto.FLOAT, ["b", "t", DIMS])],
        initializer=[numpy_helper.from_array(table, "table")],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    (d / "onnx").mkdir(parents=True, exist_ok=True)
    onnx.save(model, str(d / "onnx/model_quantized.onnx"))
    tok = Tokenizer(models.WordLevel(VOCAB, unk_token="[UNK]"))
    tok.pre_tokenizer = pre_tokenizers.WhitespaceSplit()
    tok.save(str(d / "tokenizer.json"))
    return table


@pytest.mark.parametrize("tti", [False, True])
def test_mean_pools_real_tokens_and_normalises(tmp_path, tti):
    table = write_model(tmp_path, token_type_ids=tti)
    e = OnnxE5Embedder(tmp_path)
    out = e.embed(["leave days", "wage"])  # different lengths: second row is padded
    assert out.shape == (2, DIMS)
    want0 = table[[1, 2, 4]].mean(axis=0)
    want1 = table[[1, 3]].mean(axis=0)  # padding must not count
    np.testing.assert_allclose(out[0], want0 / np.linalg.norm(want0), rtol=1e-5)
    np.testing.assert_allclose(out[1], want1 / np.linalg.norm(want1), rtol=1e-5)
    np.testing.assert_allclose(np.linalg.norm(out, axis=1), 1, rtol=1e-5)


def test_prefix_is_configurable(tmp_path):
    table = write_model(tmp_path)
    out = OnnxE5Embedder(tmp_path, prefix="").embed(["wage"])[0]
    np.testing.assert_allclose(out, table[3] / np.linalg.norm(table[3]), rtol=1e-5)


def test_missing_model_is_reported(tmp_path):
    with pytest.raises(ModelMissing):
        find_model(tmp_path)
    (tmp_path / "tokenizer.json").write_text("{}")
    with pytest.raises(FileNotFoundError):
        OnnxE5Embedder(tmp_path)


def test_long_text_is_cut_to_the_model_limit(tmp_path, monkeypatch):
    import src.onnx_embedder as m

    write_model(tmp_path)
    monkeypatch.setattr(m, "MAX_TOKENS", 3)
    e = OnnxE5Embedder(tmp_path)
    assert e._ids("leave wage days leave") == [2, 3, 2]  # first two kept, then the last token


def write_unigram(d):
    """A small XLM-R-shaped tokenizer: NFKC + space squeeze, Metaspace, Unigram, <s> ... </s>."""
    from tokenizers import Regex, normalizers, processors
    from tokenizers import pre_tokenizers as pt

    pieces = [("<s>", 0.0), ("<pad>", 0.0), ("</s>", 0.0), ("<unk>", 0.0)]
    words = ["▁", "▁ال", "ال", "إجازة", "▁إجازة", "▁الإجازة", "ة", "ا", "ل", "إ", "ج", "ز", "س", "ن", "و", "ي", "▁سنوية", "سنوي",
             "▁leave", "le", "ave", "a", "e", "l", "v", "▁l", ".", "▁.", "١", "٢", "1", "2", "▁12", "中", "▁中文", "文"]
    rnd = __import__("random").Random(1)
    pieces += [(w, -rnd.uniform(1, 12)) for w in words]
    tok = Tokenizer(models.Unigram(pieces, unk_id=3, byte_fallback=False))
    tok.normalizer = normalizers.Sequence([normalizers.NFKC(), normalizers.Replace(Regex(" {2,}"), " ")])
    tok.pre_tokenizer = pt.Metaspace(replacement="▁", prepend_scheme="always")
    tok.post_processor = processors.TemplateProcessing(single="<s> $A </s>", special_tokens=[("<s>", 0), ("</s>", 2)])
    tok.add_special_tokens(["<s>", "<pad>", "</s>", "<unk>"])
    tok.save(str(d / "tokenizer.json"))
    return tok


def test_slim_tokenizer_matches_the_full_one_on_arabic_and_latin(tmp_path):
    from src.onnx_embedder import SlimUnigram, build_slim_tokenizer

    full = write_unigram(tmp_path)
    kept = build_slim_tokenizer(tmp_path / "tokenizer.json", tmp_path / "tokenizer.slim.json")
    slim = SlimUnigram(tmp_path / "tokenizer.slim.json")
    assert kept == 33  # the 3 CJK pieces are dropped
    rnd = __import__("random").Random(0)
    alphabet = "الإجازةسنويةو leav12١٢.ﻻé  "
    texts = ["الإجازة السنوية", "leave  12.", "", "   ", "ﻻ"] + ["".join(rnd.choice(alphabet) for _ in range(rnd.randint(1, 40))) for _ in range(500)]
    for t in texts:
        assert slim.encode(t) == full.encode(t).ids, t
    assert slim.encode("لل", add_special_tokens=False) == full.encode("لل", add_special_tokens=False).ids


def test_slim_tokenizer_turns_dropped_scripts_into_one_unknown(tmp_path):
    from src.onnx_embedder import SlimUnigram, build_slim_tokenizer

    write_unigram(tmp_path)
    build_slim_tokenizer(tmp_path / "tokenizer.json", tmp_path / "tokenizer.slim.json")
    slim = SlimUnigram(tmp_path / "tokenizer.slim.json")
    ids = slim.encode("中文", add_special_tokens=False)
    assert ids[-1] == 3 and ids.count(3) == 1  # fused run of unknowns


def test_embedder_prefers_the_slim_tokenizer(tmp_path):
    from src.onnx_embedder import SlimUnigram, build_slim_tokenizer

    write_model(tmp_path)  # word-level tokenizer.json: build_slim_tokenizer refuses it
    with pytest.raises(ValueError):
        build_slim_tokenizer(tmp_path / "tokenizer.json", tmp_path / "s.json")
    write_unigram(tmp_path)
    build_slim_tokenizer(tmp_path / "tokenizer.json", tmp_path / "tokenizer.slim.json")
    e = OnnxE5Embedder(tmp_path, prefix="")
    assert isinstance(e.tokenizer, SlimUnigram)
    assert e.token_ids("leave", add_special_tokens=False) == e.tokenizer.encode("leave", add_special_tokens=False)
