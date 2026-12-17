# Running the project in Docker

The project splits into five containers. Each one can be built and tested on its own,
and `compose.yaml` in the repo root wires them together. You only need Docker Desktop:
no Python or Node on your machine.

| Service    | What it does                                   | Image                    | Needs                          | Output                           |
|------------|------------------------------------------------|--------------------------|--------------------------------|----------------------------------|
| `tests`    | Runs the Python tests, with no network at all  | `api.Dockerfile`, `test` | nothing                        | pass/fail                        |
| `indexer`  | One-shot job: embeds both laws with bge-m3     | `api.Dockerfile`, `runtime` | Cloudflare keys             | `data/files/index.npz`           |
| `mapper`   | One-shot job: pairs new-law articles with old  | `api.Dockerfile`, `runtime` | the index, plus LLM key or `--no-llm` | `data/files/article_map.json` |
| `api`      | FastAPI: `POST /ask`, `GET /health` on :8000   | `api.Dockerfile`, `runtime` | index + LLM key to answer  | JSON answers                     |
| `web`      | React UI on nginx :8080; forwards `/api` to `api` | `web.Dockerfile`, `serve` | `api` healthy             | the site                         |
| `web-test` | Front-end type check + vitest, no network       | `web.Dockerfile`, `test` | nothing                        | pass/fail                        |

One Python image does four jobs (tests, indexer, mapper, api): same code, different `command`.
The jobs and tests sit behind compose `profiles`, so `docker compose up` starts only `api` and `web`.
There is no vector database container on purpose: about 600 vectors fit in one NumPy file.

## Secrets

Copy `.env.example` to `.env` and fill it in. Compose reads it at run time; it is in
`.gitignore` and `.dockerignore`, so it never reaches Git or an image.

```powershell
copy .env.example .env
```

The api starts without keys: `/health` then shows `index_ready: false` and `llm_configured: false`.

## Exercises, in order

Run everything from the repo root.

### 1. Offline tests (multi-stage build, a target, no network)

```powershell
docker compose run --rm tests        # expect: 144 passed, 3 skipped
docker compose run --rm web-test     # expect: 11 passed
```

Plain Docker, same thing:

```powershell
docker build -f docker/api.Dockerfile --target test -t labor-rag/api:test .
docker run --rm --network none labor-rag/api:test
```

### 2. The api alone (ports, env files, healthcheck)

```powershell
docker compose up --build api
curl http://localhost:8000/health
docker compose run --rm api python -m src.calculators   # same image, another command
```

`docker ps` shows `(healthy)` once the HEALTHCHECK in `api.Dockerfile` passes.

### 3. Build the index (one-shot job, bind mount)

Needs `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` in `.env`.

```powershell
docker compose run --rm indexer
dir data\files\index.npz
```

The file lands on your disk because `./data/files` is mounted into the container.
Restart the api (`docker compose restart api`) and `/health` shows `index_ready: true`.

### 4. Build the old/new mapping

```powershell
docker compose run --rm mapper                                     # with LLM_API_KEY
docker compose run --rm mapper python -m scripts.map_articles --no-llm   # without
```

### 5. The whole stack (networks, service DNS, depends_on)

```powershell
docker compose up --build -d
docker compose ps
docker compose logs -f api
```

Open http://localhost:8080. The UI calls `/api/ask`; nginx forwards it to `http://api:8000/ask`.
`api` is the service name, found by Docker's own DNS on the compose network, so the browser
never talks to port 8000 and no CORS setup is needed.

Stop it with `docker compose down`.

## Stretch ideas

- The api image is about 1 GB because `requirements.txt` still installs Streamlit for the old UI.
  Split the requirements and compare `docker images` before and after.
- Point the front end straight at the api instead of the proxy:
  `docker compose build --build-arg VITE_API_URL=http://localhost:8000 web`.
- Move to Kubernetes later: `api` becomes a Deployment + Service, `indexer` a Job, `.env` a Secret.

## Notes

- On Linux (not Docker Desktop), the jobs run as user 1000; if writing `index.npz` fails
  with "permission denied", run `chmod a+w data/files`.
- The index must be rebuilt whenever the chunk files change; the api refuses a stale one.
