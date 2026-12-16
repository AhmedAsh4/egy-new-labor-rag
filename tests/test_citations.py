from src.agent.citations import extract_citations


def test_english_forms():
    text = "Leave is 15 days [Article 124], see also [Enactment article 4] and [Article 47 of Law 12/2003]."
    assert extract_citations(text) == ["124", "issuance-4", "12/2003:47"]


def test_arabic_forms_with_arabic_digits():
    text = "الإجازة ١٥ يوم [مادة ١٢٤] و[مادة إصدار ٤] وفي القانون القديم [مادة ٤٧ من قانون ١٢ لسنة ٢٠٠٣]"
    assert extract_citations(text) == ["124", "issuance-4", "12/2003:47"]


def test_duplicates_kept_once_in_order():
    assert extract_citations("[Article 2] [Article 1] [Article 2]") == ["2", "1"]


def test_unbracketed_mentions_are_not_citations():
    assert extract_citations("Article 124 says so, مادة ١٢٤ كذلك") == []
