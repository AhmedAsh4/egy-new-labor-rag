"""Find article citations in an answer.

The agent is told to cite in exactly these forms:

* Law 14/2025: ``[Article 124]`` / ``[مادة ١٢٤]``
* its enactment articles: ``[Enactment article 4]`` / ``[مادة إصدار ٤]``
* Law 12/2003: ``[Article 47 of Law 12/2003]`` / ``[مادة ٤٧ من قانون ١٢ لسنة ٢٠٠٣]``
"""

from __future__ import annotations

import re

from src.corpus import old_article_id, to_int

_N = r"([0-9٠-٩]+)"
_OLD = re.compile(rf"\[\s*(?:Article\s+{_N}\s+of\s+Law\s+12/2003|مادة\s+{_N}\s+من\s+(?:ال)?قانون\s+(?:12|١٢)\s+لسنة\s+(?:2003|٢٠٠٣))\s*\]")
_ENACT = re.compile(rf"\[\s*(?:Enactment\s+article\s+{_N}|مادة\s+إصدار\s+{_N})\s*\]", re.IGNORECASE)
_NEW = re.compile(rf"\[\s*(?:Article|مادة)\s+{_N}\s*\]")


def extract_citations(text: str) -> list[str]:
    """Article ids cited in ``text``, in order of first appearance."""
    found: list[tuple[int, str]] = []
    for m in _OLD.finditer(text):
        found.append((m.start(), old_article_id(to_int(m.group(1) or m.group(2)))))
    for m in _ENACT.finditer(text):
        found.append((m.start(), f"issuance-{to_int(m.group(1) or m.group(2))}"))
    for m in _NEW.finditer(text):
        found.append((m.start(), str(to_int(m.group(1)))))
    out: list[str] = []
    for _, i in sorted(found):
        if i not in out:
            out.append(i)
    return out
