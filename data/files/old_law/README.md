# Law 12/2003 (old labour law): text not added yet

The parser, index and mapping are ready; the text is not. Two attempts so far:

1. **Official sources** (the Official Gazette, the Ministry of Labour, the Court
   of Cassation and Eastlaws sites) were not reachable from the session that
   built this pipeline.
2. **`lexifina/egypt-law`** (approved as the source, December 2026),
   file `قوانين/2003/12-قانون-العمل/نص.md` at commit `7a8403d6`. Its own notes
   say it is a copy of Arabic Wikisource and "no article headings found".
   Checked here, it can't be used as is:
   - only 18 of the law's articles carry an article number (`; مادة 6:` …);
     the rest are unnumbered paragraphs, and many articles span several
     paragraphs (lists of items), so the numbering can't be rebuilt reliably;
   - it is the text as issued in 2003, not the consolidated text with the
     later amendments;
   - ministerial decrees issued under the law are appended to the same file.

   Numbering the paragraphs by guesswork would invent the law's structure, so
   the file was not imported.

## To add it

1. Put the full consolidated text (with the amendments; say which version) in
   `law-12-2003.txt` here, with each article starting on its own line as
   `مادة (١)` / `مادة ١ :` / `المادة 1 -`. Leave out decrees and commentary.
2. Record the source below (URL or Gazette issue), the date you retrieved it,
   and whether it has been spot-checked against the Official Gazette.
3. Run `python -m scripts.build_chunks --old-text data/files/old_law/law-12-2003.txt`.
   It writes `data/files/chunks_12_2003.json` and lists any missing article
   numbers; `EXPECTED_OLD_LAW_ARTICLES` in `src/corpus.py` (257, an
   assumption) should be set to the count the text actually has.
4. Rebuild the index (`python -m scripts.build_index`, needs Cloudflare keys),
   then the mapping (`python -m scripts.map_articles`, LLM check needs
   `LLM_API_KEY`; `--no-llm` pairs by similarity only, threshold
   `--min-similarity`, default 0.6).

Source: _(to fill in; needs a spot-check against the Official Gazette)_
