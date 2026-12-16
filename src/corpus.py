"""Load and split the published text of Labour Law No. 14 of 2025 into articles.

The repository's text file (``data/files/labor law.txt``) was extracted from the
Official Gazette PDF and is stored in Arabic *presentation forms* with page
headers mixed in. This module turns it into clean, logical-order Arabic and
splits it into one chunk per article:

* the 13 enactment articles (``مواد الإصدار``), written as ``( المادة الأولى )``,
  which the old ``chunks.json`` left out, and
* the 298 articles of the law itself, written as ``مادة (١) :``.

Each chunk keeps the book/part/chapter headings it sits under.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

LAW_ID = "14/2025"
OLD_LAW_ID = "12/2003"
OLD_LAW_TITLE_AR = "قانون العمل الصادر بالقانون رقم ١٢ لسنة ٢٠٠٣"
LAW_TITLE_AR = "قانون العمل الصادر بالقانون رقم ١٤ لسنة ٢٠٢٥"
LAW_TITLE_EN = "Labour Law issued by Law No. 14 of 2025"
SOURCE_AR = "الجريدة الرسمية – العدد ١٨ (تابع) فى ٣ مايو سنة ٢٠٢٥"

EXPECTED_ISSUANCE_ARTICLES = 13
EXPECTED_LAW_ARTICLES = 298

_ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"
_EXTENDED_INDIC = "۰۱۲۳۴۵۶۷۸۹"
_TO_ARABIC_INDIC = str.maketrans(_EXTENDED_INDIC, _ARABIC_INDIC)
_TO_ASCII = str.maketrans(_ARABIC_INDIC + _EXTENDED_INDIC, "0123456789" * 2)

ORDINALS = {
    "الأولى": 1,
    "الثانية": 2,
    "الثالثة": 3,
    "الرابعة": 4,
    "الخامسة": 5,
    "السادسة": 6,
    "السابعة": 7,
    "الثامنة": 8,
    "التاسعة": 9,
    "العاشرة": 10,
    "الحادية عشرة": 11,
    "الثانية عشرة": 12,
    "الثالثة عشرة": 13,
}

# Running page header printed on every Gazette page, with a page number on either side.
_PAGE_HEADER = re.compile(r"^.*الجر[يی]دة الرسم[يی]ة\s*–\s*العدد.*$", re.MULTILINE)
_ISSUANCE_HEADING = re.compile(r"\(\s*المادة\s+([^)]+?)\s*\)")
_ARTICLE_HEADING = re.compile(r"مادة\s*\(\s*([٠-٩0-9]+)\s*\)\s*:")
# "قانون العمل" on its own line marks the start of the law after the enactment articles.
_LAW_START = re.compile(r"^قانون العمل$", re.MULTILINE)
_SECTION_LINE = re.compile(r"^\(?\s*(الكتاب|الباب|الفصل)\s+(\S+)\s*\)?$")


def normalize(text: str) -> str:
    """Return logical-order Arabic text suitable for display and embedding.

    * NFKC folds presentation forms (e.g. ``ﺍﻟﻤﺎﺩﺓ``) into ordinary letters.
    * Tatweel (``ـ``), used to stretch justified lines, is removed.
    * Extended Arabic-Indic digits are mapped to Arabic-Indic digits.
    * Extraction artefacts are joined: a detached final ``ى`` (``ف ى`` → ``فى``)
      and detached tanween (``وفق ً ا`` → ``وفقًا``); private-use glyphs from the
      PDF font are mapped or dropped.
    * Gazette page headers are dropped.
    """
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\ufeff", "").replace("\u0640", "")
    text = text.translate(_TO_ARABIC_INDIC)
    text = _PAGE_HEADER.sub("", text)
    # The PDF font put some marks in the private-use area: U+E823 is tanween fath
    # ("يوم ا" → "يومًا"); U+E821/U+E825 are decorative marks with no letter value.
    text = text.replace("\ue823", "\u064b")
    text = re.sub("[\ue000-\uf8ff]", "", text)
    text = re.sub(r"(?<=[\u0621-\u064a]) ى(?=[\s.,،:؛)]|$)", "ى", text)
    text = re.sub(r"(?<=[\u0621-\u064a]) ?([\u064b-\u0652]) ?(?=[ا\s.,،]|$)", r"\1", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def to_int(digits: str) -> int:
    return int(digits.translate(_TO_ASCII))


def to_arabic_digits(n: int) -> str:
    return str(n).translate(str.maketrans("0123456789", _ARABIC_INDIC))


@dataclass
class Article:
    id: str
    law: str
    kind: str  # "issuance" (enactment article) or "article"
    number: int
    label_ar: str
    label_en: str
    content: str
    sections: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def embedding_text(self) -> str:
        """Text sent to the embedding model: label, headings, then the article."""
        head = " - ".join([self.label_ar, *self.sections])
        return f"{head}\n{self.content}"


def _strip_trailing_headings(body: str) -> tuple[str, list[tuple[str, str]]]:
    """Split section headings that trail an article's body (they belong to the next one).

    Returns the body and the headings as (level, "heading line + title line") pairs.
    """
    lines = body.split("\n")
    found: list[tuple[str, str]] = []
    i = len(lines) - 2
    while i >= 0:
        m = _SECTION_LINE.match(lines[i].strip())
        if not m:
            break
        found.insert(0, (m.group(1), _heading(lines[i], lines[i + 1])))
        del lines[i : i + 2]
        i -= 2
    return "\n".join(lines).strip(), found


_LEVELS = ["الكتاب", "الباب", "الفصل"]


def _heading(level_line: str, title_line: str) -> str:
    """'( الفصل الرابع )' + 'ساعات العمل' → 'الفصل الرابع: ساعات العمل'."""
    return f"{level_line.strip().strip('()').strip()}: {title_line.strip()}"


def _apply_headings(current: list[str | None], headings: list[tuple[str, str]]) -> list[str | None]:
    current = list(current)
    for level, title in headings:
        i = _LEVELS.index(level)
        current[i] = title
        for j in range(i + 1, len(current)):
            current[j] = None
    return current


def parse(raw_text: str) -> list[Article]:
    """Split the law text into enactment articles followed by the law's articles."""
    text = normalize(raw_text)
    law_start = _LAW_START.search(text)
    if not law_start:
        raise ValueError("Could not find the 'قانون العمل' line that starts the law")

    articles: list[Article] = []

    # Enactment articles, before the law itself.
    preamble = text[: law_start.start()]
    heads = list(_ISSUANCE_HEADING.finditer(preamble))
    for i, m in enumerate(heads):
        ordinal = re.sub(r"\s+", " ", m.group(1)).strip()
        if ordinal not in ORDINALS:
            raise ValueError(f"Unknown enactment article ordinal: {ordinal!r}")
        n = ORDINALS[ordinal]
        end = heads[i + 1].start() if i + 1 < len(heads) else len(preamble)
        body = preamble[m.end() : end].strip()
        if i + 1 == len(heads):
            # The last enactment article is followed by the signature block.
            body = re.split(r"\nصدر برئاسة الجمهورية", body)[0].strip()
        articles.append(
            Article(
                id=f"issuance-{n}",
                law=LAW_ID,
                kind="issuance",
                number=n,
                label_ar=f"المادة {ordinal} من مواد الإصدار",
                label_en=f"Enactment article {n}",
                content=body,
                sections=["مواد الإصدار"],
            )
        )

    # The law's own articles.
    law = text[law_start.end() :]
    heads = list(_ARTICLE_HEADING.finditer(law))
    sections: list[str | None] = [None, None, None]
    sections = _apply_headings(sections, _leading_headings(law[: heads[0].start()]) if heads else [])
    for i, m in enumerate(heads):
        n = to_int(m.group(1))
        end = heads[i + 1].start() if i + 1 < len(heads) else len(law)
        body, trailing = _strip_trailing_headings(law[m.end() : end].strip())
        articles.append(
            Article(
                id=str(n),
                law=LAW_ID,
                kind="article",
                number=n,
                label_ar=f"مادة ({to_arabic_digits(n)})",
                label_en=f"Article {n}",
                content=body,
                sections=[s for s in sections if s],
            )
        )
        sections = _apply_headings(sections, trailing)
    return articles


def _leading_headings(text: str) -> list[tuple[str, str]]:
    """Headings that come before the first article (e.g. Book 1, Part 1)."""
    lines = [line.strip() for line in text.strip().split("\n") if line.strip()]
    out = []
    i = 0
    while i < len(lines) - 1:
        m = _SECTION_LINE.match(lines[i])
        if m:
            out.append((m.group(1), _heading(lines[i], lines[i + 1])))
            i += 2
        else:
            i += 1
    return out


def validate(articles: list[Article]) -> None:
    """Fail loudly if the split does not match the published law's structure."""
    issuance = [a.number for a in articles if a.kind == "issuance"]
    law = [a.number for a in articles if a.kind == "article"]
    if issuance != list(range(1, EXPECTED_ISSUANCE_ARTICLES + 1)):
        raise ValueError(f"Expected enactment articles 1..{EXPECTED_ISSUANCE_ARTICLES}, got {issuance}")
    if law != list(range(1, EXPECTED_LAW_ARTICLES + 1)):
        raise ValueError(f"Expected articles 1..{EXPECTED_LAW_ARTICLES} in order")
    empty = [a.id for a in articles if not a.content.strip()]
    if empty:
        raise ValueError(f"Empty articles: {empty}")


def load_law_text(path: str | Path) -> list[Article]:
    raw = Path(path).read_text(encoding="utf-8-sig")
    articles = parse(raw)
    validate(articles)
    return articles


def save_chunks(articles: list[Article], path: str | Path) -> None:
    Path(path).write_text(
        json.dumps([a.to_dict() for a in articles], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def load_chunks(path: str | Path) -> list[Article]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [Article(**d) for d in data]


# --- Law 12/2003 (the old law) -------------------------------------------------
#
# Source: Manshurat Qanuniya (manshurat.org/node/63713), the text as last amended
# by Law 180/2008; see data/files/old_law/README.md. Layout:
#
#   enactment articles  "المادة 1" .. "المادة 8"
#   the law             "المادة 1" .. "المادة 257" (numbering restarts)
#   section lines       "الكتاب الثاني - علاقات العمل الفردية - الباب الأول - التشغيل"
#   signature           "حسني مبارك" / "رئيس الجمهورية" after the last article
#
# Headings are whole lines; forms like "مادة (١)" and "مادة ٤ :" are accepted too.

EXPECTED_OLD_LAW_ARTICLES = 257  # confirmed: the Manshurat text has 1..257 with no gaps
EXPECTED_OLD_ISSUANCE_ARTICLES = 8
_OLD_HEADING = re.compile(r"^[ \t]*(?:ال)?مادة[ \t]*\(?[ \t]*([٠-٩0-9]+)[ \t]*\)?[ \t]*[.:\-–]?[ \t]*$", re.MULTILINE)
_OLD_SECTION = re.compile(r"^\s*(الكتاب|الباب|الفصل)\s+\S+")
_PUNCT_ONLY = re.compile(r"^\s*[.،,:؛\-–]+\s*$")  # stray "." lines in the source
_OLD_SIGNATURE = re.compile(r"\n\s*حسني مبارك\s*\n")


def old_article_id(number: int) -> str:
    """Ids of old-law articles: '12/2003:47'. Law 14/2025 keeps its plain ids ('124')."""
    return f"{OLD_LAW_ID}:{number}"


def old_issuance_id(number: int) -> str:
    return f"{OLD_LAW_ID}:issuance-{number}"


def _old_section_headings(line: str) -> list[tuple[str, str]]:
    """'الكتاب الثاني - علاقات العمل - الباب الأول - التشغيل' → [(الكتاب, ...), (الباب, ...)]."""
    parts = [p.strip() for p in line.split(" - ")]
    out: list[tuple[str, str]] = []
    i = 0
    while i < len(parts):
        m = _OLD_SECTION.match(parts[i])
        if not m:
            i += 1
            continue
        title = parts[i + 1] if i + 1 < len(parts) and parts[i + 1] and not _OLD_SECTION.match(parts[i + 1]) else ""
        out.append((m.group(1), f"{parts[i]}: {title}" if title else parts[i]))
        i += 2 if title else 1
    return out


def _split_old_body(body: str) -> tuple[str, list[tuple[str, str]]]:
    """Separate section lines (they apply to the articles that follow) from the article text."""
    kept: list[str] = []
    headings: list[tuple[str, str]] = []
    for line in body.split("\n"):
        if _OLD_SECTION.match(line):
            headings.extend(_old_section_headings(line))
        elif line.strip() and not _PUNCT_ONLY.match(line):
            kept.append(line.strip())
    return "\n".join(kept), headings


def parse_old_law(raw_text: str) -> list[Article]:
    """Split Law 12/2003 into enactment articles and the law's articles.

    Articles before the numbering restarts at 1 are enactment articles. An
    article repeated with identical text (91 and 191 in the Manshurat copy) is
    kept once; a repeat with different text is kept, and validate_old_law
    rejects it.
    """
    text = normalize(raw_text)
    sig = _OLD_SIGNATURE.search(text)
    if sig:
        text = text[: sig.start()]
    heads = list(_OLD_HEADING.finditer(text))
    numbers = [to_int(m.group(1)) for m in heads]
    restart = next((i for i in range(1, len(numbers)) if numbers[i] < numbers[i - 1]), 0)
    if restart and numbers[restart] != 1:
        restart = 0  # a stray out-of-order number is not a restart
    articles: list[Article] = []
    seen: dict[tuple[str, int], str] = {}
    sections: list[str | None] = [None, None, None]
    for i, m in enumerate(heads):
        n = numbers[i]
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        body, headings = _split_old_body(text[m.end() : end])
        issuance = i < restart
        if (("i" if issuance else "a"), n) in seen and seen[(("i" if issuance else "a"), n)] == body:
            sections = _apply_headings(sections, headings)
            continue
        seen[(("i" if issuance else "a"), n)] = body
        if issuance:
            art = Article(
                id=old_issuance_id(n),
                law=OLD_LAW_ID,
                kind="issuance",
                number=n,
                label_ar=f"المادة ({to_arabic_digits(n)}) من مواد إصدار القانون رقم ١٢ لسنة ٢٠٠٣",
                label_en=f"Enactment article {n} of Law 12/2003",
                content=body,
                sections=["مواد الإصدار"],
            )
        else:
            art = Article(
                id=old_article_id(n),
                law=OLD_LAW_ID,
                kind="article",
                number=n,
                label_ar=f"مادة ({to_arabic_digits(n)}) من القانون رقم ١٢ لسنة ٢٠٠٣",
                label_en=f"Article {n} of Law 12/2003",
                content=body,
                sections=[s for s in sections if s],
            )
        articles.append(art)
        sections = _apply_headings(sections, headings)
    return articles


def validate_old_law(articles: list[Article], expected: int = EXPECTED_OLD_LAW_ARTICLES) -> list[int]:
    """Return the article numbers missing from 1..expected; raise on duplicates or empty text."""
    articles = [a for a in articles if a.kind == "article"]
    numbers = [a.number for a in articles]
    dupes = sorted({n for n in numbers if numbers.count(n) > 1})
    if dupes:
        raise ValueError(f"Duplicate old-law articles: {dupes}")
    empty = [a.id for a in articles if not a.content.strip()]
    if empty:
        raise ValueError(f"Empty old-law articles: {empty}")
    return sorted(set(range(1, expected + 1)) - set(numbers))
