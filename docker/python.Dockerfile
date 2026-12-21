# Python images. Build context is the repo root (see compose.yaml).
#
#   retrieval  BM25 + e5-small (ONNX Runtime) + RRF        requirements-retrieval.txt
#   agent      LangGraph + Groq, searches via retrieval    requirements-agent.txt
#   jobs       index / mapping / dense vectors / eval,     both of the above + requirements-ingest.txt
#              and the Azure ingestion (scripts/ingest)
#   test       offline pytest                              jobs + requirements-dev.txt
#
# Every image runs as uid 1000 and holds no secret: the Groq key arrives at run
# time as a Compose secret (/run/secrets/groq_api_key).

FROM python:3.12-slim AS python
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
# /models: a new named volume copies this directory's owner, so uid 1000 can fill it.
RUN useradd --create-home --uid 1000 app && mkdir -p /models && chown app:app /models

# ---- retrieval -------------------------------------------------------------
FROM python AS retrieval
COPY requirements-retrieval.txt .
# sympy (onnxruntime's model tools) and huggingface_hub (tokenizers' downloader) are never
# imported at run time: dropping them and pip saves ~100 MB.
RUN pip install -r requirements-retrieval.txt \
 && pip uninstall -y -q sympy mpmath huggingface-hub hf-xet pip
COPY src/ src/
COPY data/files/chunks.json data/files/chunks_12_2003.json data/files/
USER app
ENV E5_MODEL_DIR=/models/multilingual-e5-small \
    DENSE_FILE=/app/web/public/search-dense.json
EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=4)"]
CMD ["uvicorn", "src.retrieval_service:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1", "--no-access-log"]

# ---- agent -----------------------------------------------------------------
FROM python AS agent
COPY requirements-agent.txt .
RUN pip install -r requirements-agent.txt && pip uninstall -y -q pip
COPY src/ src/
COPY data/files/chunks.json data/files/chunks_12_2003.json data/files/
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]
CMD ["uvicorn", "src.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]

# ---- jobs: one-shot scripts ------------------------------------------------
FROM python AS jobs
COPY requirements-agent.txt requirements-retrieval.txt requirements-ingest.txt ./
RUN pip install -r requirements-agent.txt -r requirements-retrieval.txt -r requirements-ingest.txt
COPY src/ src/
COPY scripts/ scripts/
COPY eval/ eval/
COPY data/files/ data/files/
COPY data/sources.json data/
RUN mkdir -p web/public && chown -R app:app /app
USER app
ENV E5_MODEL_DIR=/models/multilingual-e5-small
CMD ["python", "-c", "print('Pick a job: docker compose --profile jobs run --rm <indexer|mapper|model-fetch|dense-index|eval>')"]

# ---- test: offline pytest (no keys, no network) ----------------------------
FROM jobs AS test
USER root
COPY requirements-dev.txt requirements.txt pytest.ini ./
RUN pip install pytest==8.3.4 httpx onnx==1.17.0
COPY tests/ tests/
COPY web/public/search-index.json web/public/
USER app
CMD ["pytest", "-q"]
