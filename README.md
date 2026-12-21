# Egyptian Labor Law RAG System ⚖️

A Retrieval-Augmented Generation (RAG) system for answering questions about the New Egyptian Labor Law No. 14 of 2025.

> **Portfolio demo, not legal advice.** This project shows how a legal assistant can be built. Its answers and
> figures may be wrong, and some calculations rest on stated assumptions where the law is silent (see
> [Calculation tools](#-calculation-tools)). For a real problem, ask a lawyer or the labour office.

## ☁️ Azure deployment at $0 a month

The public demo is designed to run on Azure's always-free offerings only (pay-as-you-go, no trial
credit): an **Azure Static Web App on the Free plan**, whose managed functions are the API, and
**one Cosmos DB for NoSQL account on the free tier**. The LLM and the ingestion run outside Azure,
also free. [COST.md](COST.md) lists every resource, its free limit and what happens at it;
[docs/azure/setup.md](docs/azure/setup.md) is the order to set it up in;
[docs/azure/infra-checklist.md](docs/azure/infra-checklist.md) lists the resources and properties for the Bicep.

```mermaid
flowchart LR
    user(["Visitor's browser"]) -->|HTTPS| swa
    subgraph azure ["Azure: Policy + a $1 budget"]
        subgraph swa ["Static Web App, Free"]
            web["web/: React site<br/>BM25 in the browser as a fallback"]
            api["/api: Python managed functions<br/>e5 query embedding, BM25, RRF,<br/>abstain gate, rate limits"]
        end
        subgraph cosmos ["Cosmos DB free tier: 1000 RU/s, 25 GB"]
            chunks[("rag/chunks<br/>400 RU/s, vector index")]
            ops[("ops, 600 RU/s shared<br/>jobs, ratelimit, telemetry, sources")]
        end
    end
    api -->|VectorDistance query| chunks
    api -->|counters, telemetry| ops
    api -->|one call per question| llm["Gemini free tier<br/>Groq as fallback"]
    gha["GitHub Actions<br/>ingest, weekly re-check, deploy"] -->|OIDC, upsert| chunks
    gha -->|job status| ops
    gha -->|OIDC deploy| swa
```

**Why each choice beats the paid alternative at this scale**

| Need | Choice | Paid alternative | Why the free one wins here |
|---|---|---|---|
| Hosting + API | SWA Free with managed functions | App Service, Container Apps, a Function App (+ Storage) | One free resource serves the site and the API; Free stops at its limits instead of billing. |
| Vector store | Cosmos DB free tier, built-in vector search | Azure AI Search | ~585 vectors need no search cluster; AI Search's smallest paid tier costs more a month than this project's whole budget. |
| Keyword search | BM25 bundled in the function | Cosmos full-text search | Cosmos full-text search doesn't support Arabic; the BM25 index is 1 MB and already shared with the browser. |
| Query embeddings | multilingual-e5-small (8-bit ONNX) in the function, vocabulary pruned to 66 MB | Azure OpenAI embeddings | No per-call cost or rate limit, and it's the model the browser and the vectors already use (recall@5 0.83 hybrid vs 0.69 BM25). |
| LLM | Gemini free tier, Groq fallback | Azure OpenAI | No billing account attached, so quota runs out instead of billing; one call per question, none for off-topic questions. |
| Queue | a `jobs` container (status, retries, poison) | Service Bus | Two sources and a weekly run don't need a broker. |
| Monitoring | telemetry container + `/stats` | Application Insights | App Insights' daily cap is approximate, so it can't promise $0. |
| Secrets | SWA app settings + GitHub OIDC | Key Vault | Managed functions can't use Key Vault references, and CI needs no stored Azure password at all. |

**Security notes**

- SWA managed functions have **no managed identity**. The API signs in to Cosmos as an Entra
  service principal whose client secret is an SWA app setting (set from the CLI, never committed).
  Its custom data-plane role can read `rag/chunks` and write only `ops/*`.
  The spec's "read-only key" can't write the rate-limit counters, so it was replaced by this.
- The Cosmos account has `disableLocalAuth: true`: **no account keys exist** to leak.
- Ingestion and deploys use **GitHub OIDC** federated credentials: no Azure password or deployment token is stored anywhere.
- LLM keys live in SWA app settings only. `.env.example` lists every setting with no values.
- No raw IP is stored: rate-limit keys are salted hashes, deleted by TTL after an hour.
- **On a paid tier** this would change: a standalone Function App or Container App with a
  **managed identity** and Cosmos **RBAC** (no client secret at all), Key Vault references for the
  LLM keys, and a private endpoint taking Cosmos off the public internet. Each of those costs money,
  which is why they aren't used.

**Failure tests**

| # | Test | Where it runs | Result |
|---|---|---|---|
| 1 | A malformed PDF becomes `poison` after 3 attempts; the batch goes on | `tests/test_ingest.py` | passes (offline) |
| 2 | An LLM 429 or timeout returns "the demo is busy" (HTTP 503 with the message) | `tests/test_cloud_api.py` | passes (offline): Gemini fails, Groq is tried, then the message |
| 3 | A Cosmos 429 is retried by the SDK with no data loss (chunks at the 400 RU/s minimum) | `scripts/throttle_test.py` | written; needs the real account (the emulator doesn't throttle) |
| 4 | The same file twice gives no duplicate chunks | `tests/test_ingest.py`, and the emulator | passes: a re-run writes 0, a forced re-run writes 0, a copy under another id is marked `duplicate`; 585 chunks before and after on the emulator |
| 5 | Creating a Storage account is denied by policy | your CLI, after the guardrails | pending: needs the subscription |

Run the Azure path locally at no cost with the Cosmos DB emulator
(`docker compose --profile cosmos ...`, see [compose.yaml](compose.yaml)). Retrieval through the
emulator's real vector index gives the same recall@5 (0.83) as the in-memory tests.

## 📊 Evaluation

How well does it find the right article, and does it stay honest when the law has no answer?
All numbers come from scripts in this repo on **54 questions about Law 14/2025**: 30 in formal
Arabic, 12 in Egyptian dialect and 12 in English, each tagged with the article(s) that answer
it, plus 8 questions the labour law does not answer ([`eval/questions.json`](eval/questions.json)).
The gold labels are a **draft** written from the article texts and still need a human review.

### Retrieval (`python -m scripts.eval_retrieval`)

| System | Recall@5 | Recall@10 | MRR | R@5 formal | R@5 dialect | R@5 English |
|---|---|---|---|---|---|---|
| BM25 keyword search | **0.69** | 0.70 | 0.57 | 0.97 | 0.67 | 0.00 |
| BM25 + LLM query rewrite | pending: needs an LLM key | | | | | |
| Dense, multilingual-e5-small (browser) | pending: vectors not built yet | | | | | |
| Hybrid BM25 + e5, RRF (browser) | pending: vectors not built yet | | | | | |
| Dense, bge-m3 (agent) | pending: needs Cloudflare keys | | | | | |
| Hybrid BM25 + bge-m3, RRF (agent) | pending: needs Cloudflare keys | | | | | |

Recall@k is the share of gold articles in the top k; MRR is 1 / rank of the first gold article
(top 10). Keyword search is near perfect when the question uses the law's own words (0.97) and
useless in English (0.00): there is no word overlap. That gap is why the project has dense
search (multilingual embeddings match meaning across languages), RRF to keep BM25's precision
on exact terms, and an optional rewrite of dialect and English questions into formal Arabic.

Stopwords are matched on the word itself (also with a leading و/ف, and with an attached pronoun
after a particle, as in فيها or منه), never on its stem. Earlier, content words whose stem equals a
stopword were dropped: هيئة, مائة/بالمائة, الفئات, الغير, ودية. Fixing that left the numbers above
unchanged, because no eval question uses those words. Queries that do now use them; for example,
"خمسة وعشرين بالمائة" now ranks the overtime-pay articles first.

### Abstention

`search_law` refuses to return evidence when its best match is too weak, and the agent then
says the law doesn't seem to cover the question instead of guessing (`src/abstain.py`). The
signal is keyword coverage: the idf-weighted share of the query's terms found in the top
article. On formal-Arabic search queries (the agent is told to search in formal Arabic) the
threshold of **0.37** keeps 97% of the 30 answerable questions but rejects only **2 of 8**
unanswerable ones. Questions on tax, nationality or driving licences share generic legal words
("إجراءات", "شروط", "تجديد") with the labour law, so word overlap alone can't tell them apart.
The gate therefore only catches clearly off-topic searches; the prompt still tells the model to
say when the results don't cover the question, and the answer eval measures both. The dense
threshold is a placeholder until the vectors exist. The threshold is provisional.

### Answers (`GROQ_API_KEY=... python -m scripts.eval_answers`)

| Metric | Value |
|---|---|
| Cited articles that exist | pending: needs an LLM key |
| Citations whose article supports the claim (LLM judge) | pending |
| Answerable: cites a gold article / wrongly declined | pending |
| Unanswerable: declined | pending |

The answer eval runs the real agent on 18 answerable questions and the 8 unanswerable ones;
the same model then judges, claim by claim, whether each cited article supports the sentence
that cites it. Its scoring is tested offline with scripted models (`tests/test_answer_eval.py`).

**To fill the pending rows** (on a PC or Colab, with the keys in `.env`):

```bash
pip install -r requirements-embed.txt
python -m scripts.build_dense_index          # browser vectors, then commit web/public/search-dense.json
python -m scripts.eval_retrieval             # BM25, +rewrite, e5 and bge-m3 rows as keys allow
python -m scripts.eval_answers               # needs GROQ_API_KEY
```

Results are written to `eval/results/` (JSON per question plus a Markdown table).

## 🌟 Features

- **Search without keys**: BM25 keyword search over both laws, built at build time into a static file and run in the browser (and by the agent), no model or API key needed
- **Hybrid search**: BM25 fused with dense similarity by reciprocal rank fusion (bge-m3 for the agent, multilingual-e5-small in the browser), with long articles split into sub-chunks for the 512-token embedder
- **Measured, not assumed**: a retrieval eval (recall@k, MRR) and an answer eval (citation accuracy, abstention), see [Evaluation](#-evaluation)
- **Abstains when the law is silent**: weak search matches return no evidence, and the agent says so instead of guessing
- **Calculation tools**: end-of-service amounts, annual leave, notice and overtime under Law 14/2025, each with step-by-step working and article citations (`src/calculators/`)
- **Smart Answer Generation**: Powered by compatible language models for accurate, citation-backed responses
- **Bilingual Support**: Handles both Arabic and English queries seamlessly
- **Related Questions**: Automatically generates contextual follow-up questions
- **Modern UI**: Beautiful Streamlit interface with RTL support for Arabic
- **RESTful API**: FastAPI backend for easy integration

## 📁 Project Structure

```
egy-new-labor-rag/
├── src/
│   ├── app.py              # Streamlit frontend
│   ├── api.py              # FastAPI backend (the agent service)
│   ├── retrieval_service.py # Retrieval service: BM25 + e5-small (ONNX) + RRF over HTTP
│   ├── remote_rag.py       # The agent's client for the retrieval service (RETRIEVAL_URL)
│   ├── onnx_embedder.py    # e5-small query/passage embeddings on ONNX Runtime, slim tokenizer
│   ├── rag.py              # Retrieval over both laws (lexical / semantic / hybrid)
│   ├── hybrid.py           # RRF fusion and the browser's int8 dense index
│   ├── chunking.py         # Sub-chunks for articles over the embedder's limit
│   ├── abstain.py          # Retrieval confidence and the abstention threshold
│   ├── query_rewrite.py    # Optional dialect/English -> formal Arabic rewrite
│   ├── answer_eval.py      # Citation-accuracy scoring for the answer eval
│   ├── llm.py              # OpenAI-compatible chat model settings (Groq default)
│   ├── mapping.py          # Old/new article mapping (bge-m3 + LLM check)
│   ├── agent/              # LangGraph agent: tools, graph, citation check
│   ├── corpus.py           # Text cleanup and article splitting
│   ├── embeddings.py       # bge-m3 on Cloudflare Workers AI
│   ├── vector_index.py     # NumPy vector index
│   └── calculators/        # Law 14/2025 calculation tools
├── scripts/
│   ├── build_chunks.py     # labor law.txt -> chunks.json
│   ├── build_index.py      # chunks -> index.npz (needs Cloudflare keys)
│   └── map_articles.py     # index -> article_map.json (old/new mapping)
├── tests/                  # pytest, runs offline
├── data/
│   ├── extract_text_from_pdf.py
│   └── files/
│       ├── chunks.json     # 311 articles (13 enactment + 298)
│       ├── chunks_12_2003.json # Law 12/2003: 8 enactment + 257 articles
│       ├── old_law/        # Law 12/2003 text (Manshurat, amended to 2008) and its source notes
│       ├── index.npz       # Vector index (built by scripts/build_index.py)
│       ├── article_map.json # Old/new mapping (built by scripts/map_articles.py)
│       └── labor law.txt   # Source legal text
├── docker/
│   ├── python.Dockerfile   # retrieval, agent, one-shot jobs, tests (multi-stage)
│   ├── web.Dockerfile      # React build + nginx
│   ├── nginx.conf          # serves the UI (Traefik routes /api and /retrieval)
│   └── README.md           # what each Docker file is for
├── compose.yaml            # gateway (Traefik) + web + retrieval + agent, jobs, tests
├── DEPLOY.md               # exact commands: local stack and the 1 GB Oracle VM
├── requirements.txt
├── .gitignore
└── README.md
```

## 🚀 Getting Started

### Prerequisites

- Python 3.11+ (LangGraph needs it; Docker uses 3.12)

### Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/AhmedAsh4/egy-new-labor-rag.git
   cd egy-new-labor-rag
   ```

2. **Create virtual environment**
   ```bash
   python -m venv .venv
   # Windows
   .venv\Scripts\activate
   # Linux/Mac
   source .venv/bin/activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure keys**: copy `.env.example` to `.env` and fill in the Cloudflare and LLM settings.

5. **Prepare data**
   ```bash
   # Split the law into articles (already committed in data/files/chunks.json)
   python -m scripts.build_chunks

   # Law 12/2003 (already committed in data/files/chunks_12_2003.json)
   python -m scripts.build_chunks --old-text "data/files/old_law/law-12-2003.txt"

   # Embed every law present and write data/files/index.npz (needs CLOUDFLARE_* keys)
   python -m scripts.build_index

   # Optional, needs both laws: map new articles to old ones (LLM check needs LLM_API_KEY)
   python -m scripts.map_articles          # LLM checks ~130 unsure pairs, 2 per request, gpt-oss-120b then gpt-oss-20b on limits (~30 min); a rerun asks only articles without a usable answer
   python -m scripts.map_articles --no-llm # similarity only, pairs below 0.78 left unpaired
   ```
   Until the index exists, `/ask` answers 503 and `/health` reports `"index_ready": false`.
   Without `LLM_API_KEY`, `/ask` answers 503 too.

6. **Run the tests** (no network or keys needed)
   ```bash
   pip install -r requirements-dev.txt
   pytest
   ```

### Running the Application

#### Option 1: Streamlit App (Recommended)
```bash
streamlit run src/app.py
```
Visit `http://localhost:8501`

#### Option 2: FastAPI Backend Only
```bash
python src/api.py
```
API available at `http://localhost:8000`

#### Option 3: Docker Compose (gateway + web + retrieval + agent)
```bash
touch secrets/groq_api_key                      # or put your Groq key in it
docker compose --profile local up -d --build    # http://localhost:8080
```
[DEPLOY.md](DEPLOY.md) has the production commands (HTTPS on a 1 GB VM) and the
measured RAM per service; [docker/README.md](docker/README.md) explains each file.

## 🔧 API Usage

### Query Endpoint

```bash
POST http://localhost:8000/ask
Content-Type: application/json

{
  "query": "كم عدد أيام الإجازة السنوية للعامل؟"
}
```

Optional `history`: up to 6 earlier turns, `[{"role": "user" | "assistant", "content": "..."}]`.

**Response:**
```json
{
  "answer": "الإجازة السنوية ١٥ يوم في أول سنة ... [مادة ١٢٤]",
  "related_questions": [],
  "citations": [{"id": "124", "law": "14/2025", "label_ar": "...", "label_en": "Article 124"}],
  "grounded": true
}
```

`answer` and `related_questions` are what the React frontend reads; `related_questions` is
always empty for now (it would cost a second LLM call per answer). `grounded` is false when
the agent could not back its answer with articles; the answer is then a short fallback.

Errors: 422 bad input, 429 busy (two answers at a time), 503 index or LLM key missing,
502 the LLM or embedding call failed.

### Health Check
```bash
GET http://localhost:8000/health
```

## 🛠️ Tech Stack

- **Keyword search**: BM25 with Arabic normalisation and light stemming, in Python and in the browser
- **Embeddings (optional)**: `@cf/baai/bge-m3` on Cloudflare Workers AI (1024 dimensions)
- **Vector index**: NumPy, exact cosine search (about 0.6 MB for the whole law)
- **LLM**: any OpenAI-compatible chat endpoint (`LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`); default Groq `openai/gpt-oss-120b`
- **Agent**: LangGraph (tool calling, citation check)
- **Backend**: FastAPI
- **Frontend**: React + Vite (`web/`, deployed to Azure Static Web Apps); the older Streamlit app is in `src/app.py`

## 📊 Agent pipeline

1. The LangGraph agent gets the question (and recent history) and calls tools:
   `search_law` (bge-m3 + NumPy index, filtered to Law 14/2025 or 12/2003), the four
   calculators, and `compare_old_new` (needs `article_map.json`).
2. At most 4 tool rounds.
3. **Citation check**: the answer must cite at least one article, and only articles a tool
   returned. Otherwise the agent gets one correction; after that a fallback answer is sent.

Citation forms: `[Article 124]` / `[مادة ١٢٤]`, `[Enactment article 4]` / `[مادة إصدار ٤]`,
`[Article 47 of Law 12/2003]` / `[مادة ٤٧ من قانون ١٢ لسنة ٢٠٠٣]`.

## 🧮 Calculation tools

```python
from src.calculators import annual_leave, end_of_service, notice, overtime

r = notice(monthly_wage=6000, ended_by="employer")
r.amount          # Decimal('18000.00')
r.steps           # working, each step with its articles
r.articles        # ['156', '164']
r.open_questions  # readings that still need checking
```

Every figure cites its article. Where the law is silent, the calculators apply
a stated **assumption** and list it in `open_questions` with `kind="assumption"`,
so every result says which parts rest on it:

| Assumption | Rule used | Articles |
|---|---|---|
| `hourly-wage` | hourly wage = monthly wage ÷ 30 ÷ 8 (when no hourly wage is given) | 2, 117, 121 |
| `partial-years` | partial years of service count pro rata (4 years 6 months = 4.5) | 154, 165, 172, 241 |
| `leave-first-year` | 6 to 12 months of service: leave = 15 days × months ÷ 12 | 124 |
| `worker-short-notice` | a worker who leaves without serving the notice may owe the employer their wage for the unserved part, unless the employer waived it (low confidence) | 161, 164 |

Readings of the text that should be checked by hand have `kind="check"`. List
both with `python -m src.calculators`.

**In the browser.** `web/src/lib/law/` is a TypeScript port of the same
calculators (plus `leave_pay` and `wages_due`, which the guided flow needs), so
the static site's Calculate tab gives real results with no server. It uses exact
fraction arithmetic and rounds half up to the piastre like the Python `Decimal`
code. `python -m scripts.build_calc_fixtures` records 32 cases covering every
calculator branch and all four assumptions into `tests/data/calc_cases.json`;
`tests/test_calc_fixtures.py` checks the file is current, and
`web/src/lib/law/__tests__/parity.test.ts` replays it through the TS port
(amounts, step amounts, articles, open questions and extra values must match).
After changing a rule, change both versions and rebuild the fixtures.

## 🔎 Search: keyword, dense and hybrid (RRF)

Search runs in two places, and both fuse keyword and dense rankings with
**reciprocal rank fusion** (RRF: each article scores `Σ 1 / (60 + rank)` over
the rankings it appears in; the top 50 of each ranking are fused). RRF needs no
calibration between BM25 scores and cosine similarities, so an article both
rankers like rises to the top, and a strong hit from either one still counts.

| Where | Keyword side | Dense side | Without the dense side |
|---|---|---|---|
| Agent / API (`src/rag.py`) | BM25 (`src/lexical.py`) | bge-m3 vectors in `data/files/index.npz`, queries embedded on Cloudflare Workers AI | BM25 only |
| Browser (Search tab) | BM25 (`web/src/lib/search.ts`) | multilingual-e5-small vectors in `web/public/search-dense.json`, queries embedded in the browser | BM25 only |
| Retrieval service (`src/retrieval_service.py`, Compose) | BM25 | the same e5-small vectors, queries embedded on the server with the 8-bit ONNX model | BM25 only |

In the Compose stack the agent searches through the retrieval service
(`RETRIEVAL_URL`), and the Search tab's meaning toggle asks it first
(`VITE_RETRIEVAL_URL`), so a phone does not download the 120 MB model. If the
service is not in hybrid mode or does not answer, the browser falls back to its
own model, then to BM25.

`SEARCH_BACKEND=auto|hybrid|semantic|lexical` picks the agent's backend. `auto`
is hybrid when `index.npz` exists and Cloudflare keys are set, else lexical. In
hybrid mode a query that fails to embed falls back to BM25. With `QUERY_REWRITE=1`
and an LLM key, dialect and English questions are rewritten into formal Arabic
for BM25 (dense search keeps the original); any failure searches the raw query.

**Keyword index.** `python -m scripts.build_search_index` turns the chunks of
both laws into `web/public/search-index.json` (about 850 KB, 180 KB gzipped).
Python and the browser normalise Arabic the same way and use the light10 stemmer.
On its own it is keyword search: formal Arabic words like the law's own find the
right articles, while dialect or English queries find little.

**Browser vectors (to build on a PC or Colab).** Model downloads are blocked in
the cloud workspace, so the browser's vectors are built elsewhere and committed:

```bash
pip install -r requirements-embed.txt          # sentence-transformers
python -m scripts.build_dense_index --check    # writes web/public/search-dense.json
git add web/public/search-dense.json
```

Articles longer than e5's 512-token window (a few dozen of 576 by a rough count; art. 1 runs past 1,200
words) are split into overlapping sub-chunks that keep the parent's id; search
scores an article by its best sub-chunk, so results and citations stay per article.

Until that file exists the Search tab is keyword-only and shows no toggle. Once
it exists, a "search by meaning" switch appears. Turning it on loads
Transformers.js (pinned, from jsDelivr) and the 8-bit ONNX copy of the same
model from Hugging Face, once, cached by the browser.

**Why multilingual-e5-small in the browser:**

| Model | Browser download | Quality for Arabic retrieval | Notes |
|---|---|---|---|
| **multilingual-e5-small** (chosen) | ~118 MB (q8) | good for its size | 384 dims; article vectors ~300 KB; 512-token limit (long articles are truncated) |
| paraphrase-multilingual-MiniLM-L12-v2 | ~118 MB (q8) | weaker for retrieval | trained for sentence similarity; 128-token limit |
| multilingual-e5-base | ~280 MB (q8) | better | 768 dims; heavy for phones |
| bge-m3 (the agent's model) | ~570 MB (q8) | best | too heavy for a web page; stays on the server |

Article vectors are stored as int8, each row scaled to ±127: in tests this keeps
cosine ≥ 0.9999 against float vectors and 99% of the top-10 results. Smaller
options if 118 MB is too much: embed queries on a small Cloudflare Worker with
the agent's bge-m3 (a few KB per query, but a server and keys), or keep
keyword-only search on mobile.

**Parity.** `tests/data/search_cases.json` pins the BM25 rankings and
`tests/data/hybrid_cases.json` pins RRF, dense ranking and hybrid results (with
fixed random vectors) between `src/hybrid.py` and `web/src/lib/hybrid.ts`.
`python -m scripts.build_search_index` rewrites both.

Rebuild the index whenever the chunks change (a test fails until you do).

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## ⚠️ Legal Disclaimer

This is a portfolio demo. It gives general legal information only, not legal advice: answers and figures
may be wrong, and some calculations rest on the assumptions listed above. Consult a qualified lawyer or
the labour office for a real case. The site shows the same notice on every page.

## 👨‍💻 Author

**Ahmed Ashraf**
- LinkedIn: [ahmedashraaff](https://www.linkedin.com/in/ahmedashraaff/)

