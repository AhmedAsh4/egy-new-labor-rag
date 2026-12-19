"""The generated old/new mapping must agree with pairs checked by hand.

Skipped until data/files/article_map.json exists (it needs the Law 12/2003
text, the index and normally an LLM key: see scripts/map_articles.py).
"""

import json
from pathlib import Path

import pytest

from src.mapping import Mapping

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "data/files/article_map.json"
PAIRS = json.loads((Path(__file__).parent / "data/hand_checked_pairs.json").read_text(encoding="utf-8"))["pairs"]


@pytest.mark.skipif(not MAP.exists(), reason="article_map.json not generated yet (needs the Law 12/2003 text)")
@pytest.mark.parametrize("pair", PAIRS, ids=[p["new"] for p in PAIRS])
def test_mapping_matches_hand_checked_pair(pair):
    mapping = Mapping.from_json(MAP.read_text(encoding="utf-8"))
    got = mapping.by_new(pair["new"])
    assert got is not None, f"article {pair['new']} missing from the mapping"
    assert got.old_id == pair["old"], f"{pair['subject']}: mapped to {got.old_id}"
    # Confident pairs (above the LLM check band) are kept from similarity alone as "unverified".
    assert got.relation in ("same", "amended", "unverified")


def test_fixture_is_well_formed():
    for p in PAIRS:
        assert p["new"].isdigit() and p["old"].startswith("12/2003:") and p["evidence"]
