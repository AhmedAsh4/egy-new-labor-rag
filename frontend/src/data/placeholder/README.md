# Placeholder data — NOT taken from the law

Everything in this folder is example content so the guided-flow UI can be built
and reviewed before the real work exists:

- `rules.ts` — calculation rules (multipliers, leave balances, divisors).
- `articles.ts` — article numbers/titles linked to each calculator result.
- `comparisons.ts` — Law 12/2003 vs Law 14/2025 article pairs and their text.

None of these numbers, rules, article numbers or texts were checked against
Law 12/2003 or Law 14/2025. Each record carries `placeholder: true`, and the UI
shows an "example" tag wherever it renders placeholder data. Replace a record
with reviewed data and set `placeholder: false` (or drop the flag) to remove
the tag.
