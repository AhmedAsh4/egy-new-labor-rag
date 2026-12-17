# Docker exercises: containerize the labor-law assistant yourself

You write the Docker files; the `docker-services` branch has a working answer for every step.
Only peek after you've tried. Compare with:

```powershell
git fetch origin docker-services
git diff HEAD origin/docker-services -- docker/api.Dockerfile
```

Every file here is a skeleton with `TODO` lines: `.dockerignore`, `docker/api.Dockerfile`,
`docker/web.Dockerfile`, `docker/nginx.conf`, `compose.yaml`. You need Docker Desktop and nothing else.

## The app, in one picture

```
browser ──> web (nginx :80, host :8080) ──/api──> api (FastAPI :8000)
                                                    │ reads data/files/index.npz, article_map.json
indexer job ── writes index.npz  (Cloudflare bge-m3)
mapper job  ── writes article_map.json  (index + Groq LLM, or --no-llm)
tests / web-test ── run offline, no network
```

## 0. `.dockerignore` (10 min)

Fill the TODOs. **Check:** build anything later and look at the first line of
`docker build` output: "transferring context" should be well under 5 MB.

## 1. Base + test stages of `api.Dockerfile` (30 min)

Concepts: `FROM ... AS`, `WORKDIR`, `ENV`, layer caching, `--target`.

```powershell
docker build -f docker/api.Dockerfile --target test -t labor-rag/api:test .
docker run --rm --network none labor-rag/api:test
```

**Pass:** `... passed, 3 skipped`. Then edit any file in `src/`, rebuild, and confirm the
`pip install` step says `CACHED`. If it doesn't, your COPY order is wrong.

## 2. Runtime stage (30 min)

Concepts: non-root `USER`, `EXPOSE`, `HEALTHCHECK`, `CMD`.

```powershell
docker build -f docker/api.Dockerfile --target runtime -t labor-rag/api:dev .
docker run --rm -d --name api -p 8000:8000 labor-rag/api:dev
curl http://localhost:8000/health
docker ps                     # wait ~20 s: STATUS shows (healthy)
docker exec api whoami        # app, not root
docker run --rm labor-rag/api:dev python -m src.calculators   # same image, other command
docker stop api
```

**Pass:** `/health` returns JSON with `"index_ready": false`, and the container turns healthy.

## 3. Secrets and a bind mount, still plain `docker run` (20 min)

Copy `.env.example` to `.env` and add your Cloudflare keys. Then run the indexer by hand:

```powershell
docker run --rm --env-file .env -v ${PWD}/data/files:/app/data/files labor-rag/api:dev python -m scripts.build_index
dir data\files\index.npz
```

**Pass:** `index.npz` appears on your disk. Ask yourself: why must keys never be an `ENV` or `ARG`
in the Dockerfile? (Hint: `docker history labor-rag/api:dev`.)

## 4. Front end: `web.Dockerfile` + `nginx.conf` (40 min)

Concepts: multi-stage with `COPY --from`, build args, a tiny final image.

```powershell
docker build -f docker/web.Dockerfile --target test -t labor-rag/web:test .
docker run --rm --network none labor-rag/web:test        # 11 passed
docker build -f docker/web.Dockerfile --target serve -t labor-rag/web:dev .
docker images labor-rag/web                              # serve image should be ~75 MB, test ~500 MB
```

The `/api` proxy can't work yet (no shared network). That's exercise 5.

## 5. `compose.yaml`: api + web (40 min)

Concepts: services, service-name DNS, `depends_on` with `condition: service_healthy`, `env_file`, volumes.

```powershell
docker compose up --build -d
docker compose ps                 # api (healthy), web up
curl http://localhost:8080/api/health
docker compose logs api
docker compose down
```

**Pass:** `/api/health` on port 8080 returns the api's JSON, proving nginx reaches `api:8000`.
Open http://localhost:8080 and ask a question in the chat (needs the index and `LLM_API_KEY`).

## 6. Jobs and tests in compose (20 min)

Concepts: `profiles`, `docker compose run --rm`, `network_mode: none`, YAML anchors.

```powershell
docker compose up -d                          # must NOT start indexer, mapper or tests
docker compose run --rm tests
docker compose run --rm web-test
docker compose run --rm indexer
docker compose run --rm mapper python -m scripts.map_articles --no-llm
docker compose restart api                    # /health now shows index_ready and mapping_ready true
```

## Done? Stretch goals

- Shrink the api image: `requirements.txt` still installs Streamlit for the old UI. Split it out and compare sizes.
- Push your images to GitHub's container registry (GHCR) and pull them on the OCI micro VM. Build on your PC, not the VM.
- Kubernetes (Docker Desktop's built-in cluster): api and web as Deployment + Service, web behind an Ingress,
  indexer and mapper as Jobs, `.env` as a Secret, `data/files` as a PersistentVolumeClaim.
