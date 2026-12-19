# Docker files

[DEPLOY.md](../DEPLOY.md) has the commands for running the stack locally and on the VM.
This page says what each file is for.

| File | Builds | Used by (compose.yaml) |
|---|---|---|
| `python.Dockerfile`, target `retrieval` | python:3.12-slim + `requirements-retrieval.txt` (FastAPI, NumPy, ONNX Runtime, tokenizers); no PyTorch | `retrieval` |
| `python.Dockerfile`, target `agent` | python:3.12-slim + `requirements-agent.txt` (FastAPI, LangGraph, langchain-openai); no model | `agent` |
| `python.Dockerfile`, target `jobs` | both requirement files + `scripts/` and `eval/` | `model-fetch`, `dense-index`, `indexer`, `mapper`, `eval` |
| `python.Dockerfile`, target `test` | jobs + pytest + the tests | `tests` (`network_mode: none`) |
| `web.Dockerfile`, target `serve` | Vite build, served by nginx-unprivileged on :8080 | `web` |
| `web.Dockerfile`, target `test` | type check + vitest | `web-test` (`network_mode: none`) |
| `nginx.conf` | static files, SPA fallback, cache headers, `/healthz` | `web` |

The gateway is the stock `traefik:v3.6` image configured by command-line flags in
compose.yaml. Routes come from each service's `traefik.*` labels:

| Path | Service | Middlewares |
|---|---|---|
| `/` | web | none |
| `/retrieval/*` | retrieval (prefix stripped) | rate limit 10/s, burst 20 |
| `/api/*` | agent (prefix stripped) | rate limit 1 per 6 s, burst 5 |

Profiles keep everything but the four services from starting by accident:

- `prod`: `gateway` (HTTPS for `$DOMAIN`)
- `local`: `gateway-local` (HTTP on 127.0.0.1:8080)
- `jobs`: the one-shot scripts
- `test`: the two test images

`web`, `retrieval` and `agent` have no profile and start with either gateway.

Each image installs its dependencies before copying code, so a code change
rebuilds only the last layers. The build context skips `.env`, `secrets/`,
`node_modules` and generated files (see `.dockerignore`).
