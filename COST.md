# What this costs: $0.00 a month

The demo runs on Azure **always-free** offerings only, on a pay-as-you-go subscription with no
trial credit. Every resource either stops working at its limit (it never bills), or has a
ceiling that this repository controls. Anything that could cost even $0.01 is listed below,
with its guard.

## Azure resources

| Resource | Tier | Free limit | Expected use | At the limit | Cost |
|---|---|---|---|---|---|
| Static Web App | **Free** plan | 100 GB bandwidth a month; 250 MB per environment; 2 custom domains | ~1 GB a month; **194 MB** deployed (`scripts/package_api.py` fails the deploy above 250) | stops serving: Free has no paid overage ("Unavailable") | $0 |
| Managed functions (the `/api`) | included in SWA Free | HTTP triggers only; 45 s per request | a few hundred calls a day | request times out | $0 |
| Cosmos DB for NoSQL account | **free tier**, enabled at creation | 1000 RU/s and 25 GB per subscription | exactly 1000 RU/s provisioned (400 + 600); about 6 MB of data | requests get 429 and are retried, then the API answers "busy"; RU/s are never billed past what is provisioned | $0 |
| `rag/chunks` container | manual 400 RU/s, dedicated | (counts toward the 1000) | ~585 chunks with 384-dim vectors | throttles | $0 |
| `ops` database | manual 600 RU/s, shared by 4 containers | (counts toward the 1000) | jobs, rate-limit counters (TTL 1 h), telemetry (TTL 30 days), sources | throttles | $0 |
| Backups | periodic (the default: every 4 h, 8 h retention, 2 copies) | 2 copies are free | 2 copies | n/a | $0 |
| Azure Policy (3 assignments) | built-in service | free | 3 | n/a | $0 |
| Budget + cost alerts | Cost Management | free | 1 budget, 2 alerts | e-mail | $0 |
| Entra ID app registrations (API, CI) | Entra ID Free | free | 2 | n/a | $0 |
| Data transfer Cosmos -> SWA | same region | intra-region is free | ~a few MB a day | n/a | $0 |

Not created, on purpose: Function App, Storage account, Key Vault, VMs, App Service plans,
Container Apps, API Management, AI Search, Azure OpenAI or AI Foundry, Service Bus, Front Door,
SWA Standard, **Application Insights / Log Analytics** (its daily cap is approximate, so it can't
promise $0: telemetry goes to Cosmos and the `/stats` page instead). The "Allowed resource types"
policy denies all of them.

## Outside Azure

| Piece | Tier | Limit | At the limit | Cost |
|---|---|---|---|---|
| LLM: Gemini (default) | Gemini API free tier, no billing account attached | per-minute and per-day request quotas | 429: the API tries Groq, then shows "the demo is busy" | $0 |
| LLM: Groq (fallback) | free tier | per-minute and per-day quotas | 429: "the demo is busy" | $0 |
| Embeddings | multilingual-e5-small, 8-bit ONNX, run in our own code | none | n/a | $0 |
| GitHub Actions (CI, deploy, ingestion, weekly re-check) | free for public repositories | standard runners | n/a | $0 |

The abuse limits keep the free LLM quota for real visitors: 10 questions per visitor per hour,
300 questions per day in total, questions capped at 600 characters and answers at 600 tokens.
An off-topic question is answered without calling the LLM at all.

## What could still cost money, and the guard on each

| Risk | Guard |
|---|---|
| Cosmos account created without free tier | Bicep sets `enableFreeTier: true`; a custom policy denies any account without it. Free tier can only be turned on at creation. |
| A second Cosmos account | only one free-tier account per subscription; the deny policy refuses an account without free tier. |
| More than 1000 RU/s in total (a new container with its own throughput, or raising one) | new containers go in `ops` (shared); `scripts/cosmos_local_init.py` refuses real accounts; the API and ingestion never create containers. |
| Autoscale | manual throughput only, in Bicep. |
| More than 25 GB | ~6 MB of data; TTLs on counters and telemetry. |
| Continuous backup, a second region, multi-region writes, analytical store | all off in Bicep. |
| Cosmos and the SWA in different regions | the same region for both (inter-region transfer bills per GB). |
| SWA Standard plan | `sku: Free` in Bicep; the deny policy refuses any other SKU. |
| A banned resource type | "Allowed resource types" policy (failure test 5 checks it). |
| Gemini terms | the free tier may use prompts to improve Google's products; the prompts are public law text and visitors' questions, and the site says not to enter personal data. |
| Something billing anyway | a $1/month budget with alerts at $0.01 actual spend (1%) and at 100% forecast. Budgets alert, they don't stop spending, and their data lags 8 to 24 hours: they're the last line, not the first. |

## Checking it

- Cost Management -> Cost analysis for the subscription: should read **$0.00** a week after go-live.
- The budget's e-mails at $0.01.
- `/stats` on the site: questions, busy and rate-limited counts.
- Cosmos -> Metrics -> "Total Request Units" and "Throttled requests" (429s mean the free RU/s are fully used, not a bill).
