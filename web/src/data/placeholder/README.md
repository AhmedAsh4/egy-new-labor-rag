# Placeholder data — NOT taken from the law

Everything in this folder is example content so the guided-flow UI could be
built and reviewed before the real work existed:

- `comparisons.ts` — Law 12/2003 vs Law 14/2025 article pairs and their text.

The Calculate tab no longer uses placeholders: it runs the real calculators in
`src/lib/law` (a port of `src/calculators`, checked against
`tests/data/calc_cases.json`) and shows article text from the search index.

None of these numbers, rules, article numbers or texts were checked against
Law 12/2003 or Law 14/2025. Each record carries `placeholder: true`, and the UI
shows an "example" tag wherever it renders placeholder data. Replace a record
with reviewed data and set `placeholder: false` (or drop the flag) to remove
the tag.
