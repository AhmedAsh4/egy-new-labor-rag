# Egyptian Labor Law RAG System ⚖️

A Retrieval-Augmented Generation (RAG) system for answering questions about the New Egyptian Labor Law No. 14 of 2025.

## 🌟 Features

- **Semantic Search**: bge-m3 embeddings (Cloudflare Workers AI) and a small NumPy vector index over every article, including the 13 enactment articles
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
│   ├── api.py              # FastAPI backend
│   ├── rag.py              # Retrieval over both laws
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
│   ├── api.Dockerfile      # Python image: api, tests, index/mapping jobs
│   ├── web.Dockerfile      # React build + nginx
│   ├── nginx.conf          # serves the UI, forwards /api to the api container
│   └── README.md           # step-by-step Docker guide
├── compose.yaml            # all services in one file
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
   python -m scripts.map_articles          # LLM checks ~130 unsure pairs, 2 per request: fits Groq free tier in one run (~25 min)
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

#### Option 3: Docker
```bash
cp .env.example .env        # add your keys
docker compose up --build   # api on :8000, web on :8080
```
See [docker/README.md](docker/README.md) for each service on its own.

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

- **Embeddings**: `@cf/baai/bge-m3` on Cloudflare Workers AI (1024 dimensions)
- **Vector index**: NumPy, exact cosine search (about 0.6 MB for the whole law)
- **LLM**: any OpenAI-compatible chat endpoint (`LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`); default Groq `openai/gpt-oss-120b`
- **Agent**: LangGraph (tool calling, citation check)
- **Backend**: FastAPI
- **Frontend**: Streamlit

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

Every figure comes from the law text and cites its article. Where the text is
unclear the calculators leave the amount open instead of guessing; list those
open questions with `python -m src.calculators`.

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## ⚠️ Legal Disclaimer

This system provides legal information only, not legal advice. Consult a qualified lawyer for specific legal counsel regarding Egyptian Labor Law matters.

## 👨‍💻 Author

**Ahmed Ashraf**
- LinkedIn: [ahmedashraaff](https://www.linkedin.com/in/ahmedashraaff/)

