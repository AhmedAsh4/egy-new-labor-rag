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
│   ├── rag.py              # Retrieval + answer generation
│   ├── corpus.py           # Text cleanup and article splitting
│   ├── embeddings.py       # bge-m3 on Cloudflare Workers AI
│   ├── vector_index.py     # NumPy vector index
│   └── calculators/        # Law 14/2025 calculation tools
├── scripts/
│   ├── build_chunks.py     # labor law.txt -> chunks.json
│   └── build_index.py      # chunks.json -> index.npz (needs Cloudflare keys)
├── tests/                  # pytest, runs offline
├── data/
│   ├── extract_text_from_pdf.py
│   └── files/
│       ├── chunks.json     # 311 articles (13 enactment + 298)
│       ├── index.npz       # Vector index (built by scripts/build_index.py)
│       └── labor law.txt   # Source legal text
├── docker/
│   ├── Dockerfile
│   └── docker-compose.yml
├── requirements.txt
├── .gitignore
└── README.md
```

## 🚀 Getting Started

### Prerequisites

- Python 3.10+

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

   # Embed the articles and write data/files/index.npz (needs CLOUDFLARE_* keys)
   python -m scripts.build_index
   ```
   Until the index exists, `/ask` answers 503 and `/health` reports `"index_ready": false`.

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
cd docker
docker-compose up --build
```

## 🔧 API Usage

### Query Endpoint

```bash
POST http://localhost:8000/ask
Content-Type: application/json

{
  "query": "كم عدد أيام الإجازة السنوية للعامل؟"
}
```

**Response:**
```json
{
  "answer": "عدد أيام الإجازة السنوية للعامل هو 21 يوماً في السنة [Article 48]",
  "related_questions": [
    "ما هي شروط استحقاق الإجازة السنوية؟",
    "هل يمكن تجميع الإجازات السنوية؟",
    "ما هو تعويض الإجازة السنوية؟"
  ]
}
```

### Health Check
```bash
GET http://localhost:8000/health
```

## 🛠️ Tech Stack

- **Embeddings**: `@cf/baai/bge-m3` on Cloudflare Workers AI (1024 dimensions)
- **Vector index**: NumPy, exact cosine search (about 0.6 MB for the whole law)
- **LLM**: any OpenAI-compatible chat endpoint (`LLM_URL`, `LLM_MODEL`, `LLM_API_KEY`)
- **Backend**: FastAPI
- **Frontend**: Streamlit

## 📊 RAG Pipeline

1. **Query Embedding**: user query → bge-m3 → 1024-dim vector
2. **Vector Search**: top 5 articles of Law 14/2025 by cosine similarity (each row records its law, so Law 12/2003 can be added later)
3. **Context Building**: retrieved articles plus the definitions in articles 1 and 2
4. **Answer Generation**: the LLM answers from those articles with citations
5. **Related Questions**: the LLM suggests 3 follow-ups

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

