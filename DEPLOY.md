# Deploying with Docker Compose

Four long-running services behind one gateway, sized for a 1 GB Oracle Cloud
micro VM (VM.Standard.E2.1.Micro, x86_64) with swap. Indexing, mapping,
model download and eval are one-shot jobs, not services.

```
                    :80 / :443
                  ┌────────────┐
   internet ────▶ │  gateway   │  Traefik v3.6: TLS (Let's Encrypt), routing by labels, rate limits
                  └─────┬──────┘
          ┌─────────────┼──────────────────┐
          │ /           │ /retrieval/*     │ /api/*
     ┌────▼───┐   ┌─────▼─────┐      ┌─────▼────┐        api.groq.com
     │  web   │   │ retrieval │◀─────│  agent   │───────▶ (the only outbound call)
     │ nginx  │   │ BM25 + e5 │  backend network         └──────────
     └────────┘   │  + RRF    │  (internal, no route out)
                  └───────────┘
```

| Service | Image | Does | Memory limit | Measured RAM |
|---|---|---|---|---|
| gateway | `traefik:v3.6` | HTTPS, HTTP→HTTPS redirect, routes, rate limits | 64 MB | 18 MB |
| web | `labor-rag/web` (nginx-unprivileged) | static front end; search runs in the browser | 32 MB | 5 MB |
| retrieval | `labor-rag/retrieval` | `POST /search`: BM25 + multilingual-e5-small (8-bit ONNX) + RRF, abstention signals | 448 MB | 230–270 MB steady, 355 MB peak at start |
| agent | `labor-rag/agent` | `POST /ask`: LangGraph + Groq; calls retrieval over the internal network | 256 MB | 105–130 MB |
| **total** | | | **800 MB** | **≈ 360–420 MB** |

RAM was measured with `docker stats` and each process's `VmHWM`, after 40
parallel searches and 6 agent questions (answered by a fake OpenAI-compatible
server, not Groq). The limits are ceilings, not reservations: the four
services together use under half the VM's memory, and swap absorbs the
retrieval service's start-up peak.

| Image | `docker image inspect` size | gzip of `docker save` |
|---|---|---|
| web | 76 MB | 21 MB |
| retrieval | 394 MB | 92 MB |
| agent | 438 MB | 93 MB |
| jobs (one-shot scripts) | 656 MB | 142 MB |
| traefik:v3.6 | 251 MB | 54 MB |

No image holds a secret. The Groq key is a Compose secret: the file
`secrets/groq_api_key` on the VM, mounted read-only at
`/run/secrets/groq_api_key` in the agent (and the mapper and eval jobs). It is
not in an image, an environment variable or `docker inspect`.

## 1. The VM (once)

Create an **Always Free** VM.Standard.E2.1.Micro with Ubuntu 24.04. In the
VCN's security list, allow TCP 80 and 443 from 0.0.0.0/0. Point a DNS **A**
record for `rag.ahmedashraaff.dev` at the VM's public IP. If the DNS is on
Cloudflare, keep it **DNS only** (grey cloud) until the certificate is issued:
the HTTP challenge must reach the VM.

SSH in, then:

```bash
# 2 GB swap: the 1 GB VM needs it for builds and start-up peaks
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
sudo sysctl vm.swappiness=10 && echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-swap.conf

# Oracle's Ubuntu images reject inbound traffic in iptables, besides the security list
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save

# Docker Engine + Compose plugin
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER" && newgrp docker
docker compose version
```

## 2. The code, the key and the settings

```bash
git clone https://github.com/AhmedAsh4/egy-new-labor-rag.git && cd egy-new-labor-rag
git checkout claude/compose-services        # or main, once merged

# The Groq key, typed (not pasted into the command line, so it stays out of shell history)
read -rsp "Groq API key: " GROQ && printf '%s' "$GROQ" > secrets/groq_api_key && unset GROQ; echo
chmod 600 secrets/groq_api_key
[ "$(id -u)" = 1000 ] || sudo chown 1000 secrets/groq_api_key   # the containers run as uid 1000

# Compose settings (not secrets)
cat > .env <<'EOF'
DOMAIN=rag.ahmedashraaff.dev
ACME_EMAIL=
EOF
```

`ACME_EMAIL` is optional (Let's Encrypt no longer sends expiry mail); fill it
in if you want account notices.

## 3. Build, fetch the model, embed the articles

```bash
docker compose --profile prod --profile jobs build          # ~10 min on the micro VM; uses swap

docker compose --profile jobs run --rm model-fetch          # ~135 MB from huggingface.co -> models volume
docker compose --profile jobs run --rm dense-index          # ~30 s, ~320 MB: frontend/public/search-dense.json
docker compose --profile prod build web                     # ship the new vectors to browsers too
```

`model-fetch` prints each file's SHA-256. To pin them, compare with the
values on the Hugging Face file pages for `Xenova/multilingual-e5-small`, then
add them to `.env` (`E5_SHA256_ONNX=...`, `E5_SHA256_TOKENIZER=...`): the job
then deletes a file that does not match. The copy tested for this PR had
`f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193` (onnx) and
`0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39` (tokenizer.json).
That copy came from a third-party npm mirror, so check against Hugging Face
before pinning. `E5_REVISION=<commit>` pins the download to a commit.

To build on a PC instead (faster), build there and copy the images over.
Build for the VM's architecture:

```bash
# on the PC, in the repo
DOCKER_DEFAULT_PLATFORM=linux/amd64 docker compose --profile prod --profile jobs build
docker save labor-rag/web:dev labor-rag/retrieval:dev labor-rag/agent:dev labor-rag/jobs:dev \
  | gzip | ssh ubuntu@<vm-ip> 'gunzip | docker load'
# then on the VM: the same commands with --no-build
```

## 4. Start

```bash
docker compose --profile prod up -d
docker compose --profile prod ps          # all four "(healthy)" within ~1 min
curl -s https://rag.ahmedashraaff.dev/retrieval/health    # "mode":"hybrid"
curl -s https://rag.ahmedashraaff.dev/api/health          # "search":"remote","llm_configured":true
curl -s -X POST https://rag.ahmedashraaff.dev/retrieval/search \
  -H 'Content-Type: application/json' -d '{"query":"مدة الإجازة السنوية","k":3}'
```

The first HTTPS request can take ~30 s while Traefik gets the certificate. If
it fails, `docker compose logs gateway` names the reason (usually DNS not
pointing at the VM yet, or port 80 blocked). Let's Encrypt limits failed
attempts, so fix the cause before retrying. To test against its staging server
first, add
`--certificatesresolvers.le.acme.caserver=https://acme-staging-v02.api.letsencrypt.org/directory`
to the gateway's `command` in compose.yaml.

Without the model or the vectors, retrieval still starts, in BM25 mode;
`/retrieval/health` says why (`why_not_hybrid`). The browser then keeps its own
fallbacks: meaning search with the model in the browser (if
`search-dense.json` was built), else keyword search.

## Routine

```bash
git pull && docker compose --profile prod up -d --build    # update
docker compose --profile prod logs -f --tail 100 agent      # logs (each container keeps 2 x 5 MB)
docker stats --no-stream                                     # RAM per service
docker compose --profile prod down                           # stop (volumes kept)
docker image prune -f                                        # reclaim disk after updates
```

Other jobs:

```bash
docker compose --profile jobs run --rm eval         # retrieval eval -> eval/results/ (uses the key for bm25+rewrite)
docker compose --profile jobs run --rm mapper       # rebuild article_map.json (Groq key from the secret)
docker compose --profile jobs run --rm indexer      # bge-m3 index.npz: needs CLOUDFLARE_* in .env
docker compose --profile test run --rm tests        # offline Python tests (no network)
docker compose --profile test run --rm web-test     # front-end type check + tests
```

## Local development

```bash
touch secrets/groq_api_key          # empty: the agent starts, /ask answers 503 until a key is there
docker compose --profile local up -d --build
open http://localhost:8080          # same routes as production, plain HTTP, bound to 127.0.0.1
```

`LOCAL_PORT=9000` changes the port. Without the models volume the retrieval
service runs BM25 only (run `model-fetch` to change that).

## Security notes

- Every service runs with a read-only root filesystem, `cap_drop: ALL` and
  `no-new-privileges`; the Python and nginx containers run as non-root users.
- The `backend` network is internal: retrieval has no route to the internet.
  The agent is on `edge` too, because it calls Groq.
- Rate limits at the gateway: `/api` 1 request per 6 s per client IP (burst 5),
  because every question costs a Groq call; `/retrieval` 10/s (burst 20). The
  services also return 429 when busy (agent: 2 questions at once; retrieval: 4 searches).
- Traefik reads the Docker socket (read-only) to discover routes. Anyone who
  takes over Traefik could use it to control Docker. A
  [socket proxy](https://github.com/Tecnativa/docker-socket-proxy) that only
  allows `GET /containers` narrows this; it is not set up here.
