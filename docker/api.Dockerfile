# Exercise 1 and 2: one Python image with three stages.
#   base    -> dependencies + code
#   test    -> base + dev deps + tests, runs pytest
#   runtime -> base + non-root user, runs the API
# Build context is the repo root. Fill every TODO, then check with the commands in docker/EXERCISES.md.

# ---- base -----------------------------------------------------------------
# TODO: start FROM python:3.12-slim and name the stage "base"

# TODO: set env vars so Python doesn't write .pyc files, prints logs straight away,
#       and pip keeps no cache (PYTHONDONTWRITEBYTECODE, PYTHONUNBUFFERED, PIP_NO_CACHE_DIR)

# TODO: set the working directory to /app

# TODO: copy requirements.txt ALONE and pip install it.
#       Why alone? Think about which layers Docker can reuse when you only edit src/.

# TODO: copy src/, scripts/ and data/files/ into the image

# ---- test -----------------------------------------------------------------
# TODO: new stage FROM base, named "test"
# TODO: copy requirements-dev.txt and pytest.ini, install the dev requirements
# TODO: copy tests/
# TODO: CMD runs: pytest -q

# ---- runtime --------------------------------------------------------------
# TODO: new stage FROM base, named "runtime"
# TODO: create a user "app" (uid 1000), give it ownership of /app/data, switch to it
# TODO: document port 8000
# TODO: HEALTHCHECK that calls http://localhost:8000/health.
#       Hint: slim images have no curl, but they do have python:
#       python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=4)"
# TODO: CMD runs uvicorn src.api:app on host 0.0.0.0, port 8000
