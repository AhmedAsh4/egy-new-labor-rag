# One Python image, three jobs: the API, the offline tests, and the one-shot
# index/mapping scripts. Build context is the repo root (see compose.yaml).

# ---- base: dependencies + code -------------------------------------------
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
# Requirements first, so a code change does not reinstall every package.
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY src/ src/
COPY scripts/ scripts/
COPY data/files/ data/files/

# ---- test: offline pytest (no keys, no network) ---------------------------
FROM base AS test
COPY requirements-dev.txt pytest.ini ./
RUN pip install -r requirements-dev.txt
COPY tests/ tests/
CMD ["pytest", "-q"]

# ---- runtime: the FastAPI service (also used by the indexer/mapper jobs) --
FROM base AS runtime
RUN useradd --create-home --uid 1000 app && chown -R app:app /app/data
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=4)"
CMD ["uvicorn", "src.api:app", "--host", "0.0.0.0", "--port", "8000"]
