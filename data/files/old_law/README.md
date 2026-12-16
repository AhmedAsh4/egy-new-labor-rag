# Law 12/2003 (old labour law): text not added yet

The old law's text is **not in the repo yet**. Official sources (the Official
Gazette, the Ministry of Labour, Court of Cassation and Eastlaws sites) are not
reachable from the session that built this pipeline, and attaching the
candidate public mirror (`lexifina/egypt-law` on GitHub) was not approved.

To add it:

1. Put the full text, as published (including the 2005 and 2008
   amendments, or note which version it is), in `law-12-2003.txt` here, with
   each article starting on its own line as `مادة (١)` / `مادة ١ :` /
   `المادة 1 -`.
2. Record the source (URL or Gazette issue) and the date you retrieved it below.
3. Run `python -m scripts.build_chunks --old-text data/files/old_law/law-12-2003.txt`.
   It writes `data/files/chunks_12_2003.json` and lists any missing articles.
4. Rebuild the index (`python -m scripts.build_index`), then the mapping
   (`python -m scripts.map_articles`).

Source: _(to fill in)_
