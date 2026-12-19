54 questions on Law 14/2025 (draft gold labels).

| System | Recall@5 | Recall@10 | MRR | R@5 formal | R@5 dialect | R@5 English |
|---|---|---|---|---|---|---|
| bm25 | 0.69 | 0.70 | 0.57 | 0.97 | 0.67 | 0.00 |
| bm25+rewrite | pending | | | | | (no LLM key (set GROQ_API_KEY)) |
| dense-e5 | pending | | | | | (no frontend/public/search-dense.json (run python -m scripts.build_dense_index)) |
| hybrid-e5 | pending | | | | | (no frontend/public/search-dense.json (run python -m scripts.build_dense_index)) |
| dense-bge-m3 | pending | | | | | (no Cloudflare keys (CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN)) |
| hybrid-bge-m3 | pending | | | | | (no Cloudflare keys (CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN)) |

Abstention gate (keyword coverage, src/abstain.py), on formal-Arabic search queries: threshold 0.37 keeps 97% of 30 answerable questions and rejects 25% of 8 unanswerable ones. On the raw questions it would keep ar 97%, ar-eg 17%, en 0%.
