# Law 12/2003 (old labour law)

`law-12-2003.txt` is the text of Labour Law No. 12 of 2003 as last amended
by Law No. 180 of 2008 (23 June 2008).

- **Source:** Manshurat Qanuniya (منشورات قانونية), <https://manshurat.org/node/63713>.
  Copied from the site by the repo owner and pasted in December 2026. The site
  lists the law as repealed by Labour Law No. 14 of 2025.
- **Not yet spot-checked against the Official Gazette** (الجريدة الرسمية,
  issue 14 bis, 7 April 2003, and the amending laws). Do that before relying on
  exact wording.
- **Edits to the pasted copy:** only the site's navigation lines at the top
  and its footer line were removed. The text itself is unchanged.
- **Contents:** 8 enactment articles (المادة 1–8), then the law's articles
  1–257, all numbered, with no gaps.
- **Quirks the parser handles** (`parse_old_law` in `src/corpus.py`):
  - articles 91 and 191 appear twice with identical text, and each is kept once;
  - article 223's heading is written `المادة 223.`;
  - a few articles end with a stray `.` line;
  - section lines such as `الكتاب الثاني - علاقات العمل الفردية - الباب الأول - التشغيل`
    are attached to the following articles as `sections`.

## Ids

- Articles: `12/2003:N`
- Enactment articles: `12/2003:issuance-N`

Law 14/2025 keeps its plain ids (`124`, `issuance-4`).

## Rebuilding

```bash
python -m scripts.build_chunks --old-text data/files/old_law/law-12-2003.txt  # -> data/files/chunks_12_2003.json
python -m scripts.build_index      # both laws -> index.npz (needs CLOUDFLARE_* keys)
python -m scripts.map_articles     # -> article_map.json (LLM check needs LLM_API_KEY; --no-llm: similarity only, 0.6 threshold)
```

The mapping only pairs law articles, never enactment articles.
