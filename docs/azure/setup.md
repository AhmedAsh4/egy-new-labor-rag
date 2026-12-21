# Azure setup, in order (Phase 2 hand-off)

Nothing here has been created yet. The code is ready and tested offline and against the local
Cosmos DB emulator; the steps marked **(you)** create things in your subscription.

## 0. Before anything billable exists (you)

1. Write `infra/guardrails.bicep` from [infra-checklist.md](infra-checklist.md) section 1 (budget, policies) and deploy it at subscription scope from your own CLI.
2. Check the policies in audit mode, then switch them to deny.
3. Failure test 5: try to create a Storage account; it must be refused (`RequestDisallowedByPolicy`).

## 1. Identities (you)

4. Entra app `labor-rag-ci` with a GitHub federated credential (environment `production`), Contributor on the resource group.
5. Entra app `labor-rag-api` with a client secret (note its expiry date).
6. GitHub -> Settings -> Environments -> `production`: the variables listed in the checklist.

## 2. Resources (you write `infra/main.bicep`; I review it)

7. Cosmos account (free tier at creation, one region, vector capability, `disableLocalAuth`), databases, containers, role definitions and assignments.
8. Static Web App, Free, deployment authorization policy GitHub, non-secret app settings.
9. Secret app settings once, from your shell: `az staticwebapp appsettings set` for `AZURE_CLIENT_SECRET`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `RATE_SALT`.
10. Right after creation, check in the portal: Cosmos -> Overview shows **Free tier: On**; total provisioned throughput is 1000 RU/s.

## 3. First runs (GitHub Actions)

11. Run **Ingest** by hand (`workflow_dispatch`). Expect `done` for both laws, 585 rows. Run it again: `unchanged`, 0 written (failure test 4 on the real account).
12. Push to `main` or run **Deploy**. The package step prints the size (194 MB measured here) and fails above 250 MB.
13. Open the site: ask a question, open `/stats`, call `/api/health` (`mode` should be `hybrid`).

## 4. Checks only the real account can do

- [ ] Vector search on a **free-tier** account: `/api/search` returns `mode: "hybrid"` with a `dense_top` value. (Verified here against the emulator only. If Azure refuses, the API falls back to BM25 by itself, and we decide what to do then.)
- [ ] `quantizedFlat` index accepted (the emulator only takes `diskANN`).
- [ ] RU charge of one vector query (`x-ms-request-charge`) and of an ingest run, to confirm 400 RU/s is enough.
- [ ] Cold start of the managed function, and that `.python_packages` with `skip_api_build` loads (measured locally: import 0.6 s, model load and first embedding 0.3 s, 248 MB RAM, on Python 3.11).
- [ ] Python v2 programming model (`function_app.py`) on SWA managed functions: no Microsoft page confirms or excludes it. If the routes 404, the fallback is the v1 layout (one folder per function with `function.json`), a mechanical change.
- [ ] Failure test 3: `python -m scripts.throttle_test` with `COSMOS_ENDPOINT` set and `az login` done (Data Contributor). It must print PASS.
- [ ] Gemini quotas on your key (`gemini-2.5-flash`), and that `reasoning_effort: "none"` is accepted on the OpenAI-compatible endpoint.
- [ ] Pin the model: after the first deploy, compare the downloaded files' SHA-256 with the Hugging Face page, then set `E5_SHA256_ONNX` / `E5_SHA256_TOKENIZER` and `E5_REVISION` as environment variables.
- [ ] A week later: Cost Management shows $0.00.
