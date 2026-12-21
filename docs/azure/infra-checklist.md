# Infra checklist for your Bicep (learning mode)

You write `/infra`; this lists every resource and property the code expects, with the doc to
read for each. When a file is ready, ask for a review. The deploy workflow runs
`infra/main.bicep` (resource-group scope) once it exists, with `what-if` first.

Two files:

- **`infra/main.bicep`** (resource group): the Cosmos account, databases, containers and roles, plus the Static Web App.
- **`infra/guardrails.bicep`** (subscription, `targetScope = 'subscription'`): the policies and the budget. You deploy it once from your own CLI, **before** `main.bicep`. CI never gets subscription rights.

One-command deploy and teardown (to put in `infra/README.md`):

```sh
az deployment sub create -l <region> -f infra/guardrails.bicep -p infra/guardrails.bicepparam   # once
az group create -n rg-labor-rag -l <region>
az deployment group create -g rg-labor-rag -f infra/main.bicep -p infra/main.bicepparam
az group delete -n rg-labor-rag --yes        # teardown (the guardrails stay; they cost nothing)
```

Region: one region for everything, and one where SWA hosts managed functions (West Europe,
Central US, East US 2, West US 2, East Asia). Cosmos in the same region: inter-region traffic bills.

## 1. Guardrails (subscription scope, first)

- [ ] **Budget** `Microsoft.Consumption/budgets` ([Bicep reference](https://learn.microsoft.com/azure/templates/microsoft.consumption/budgets), [quickstart](https://learn.microsoft.com/azure/cost-management-billing/costs/quick-create-budget-bicep))
  - `amount: 1`, `category: 'Cost'`, `timeGrain: 'Monthly'`, `timePeriod.startDate`: the first of this month
  - notification 1: `operator: 'GreaterThan'`, `threshold: 1` (percent of $1 = **$0.01**), `thresholdType: 'Actual'`, `contactEmails`
  - notification 2: `threshold: 100`, `thresholdType: 'Forecasted'`
  - Why: budgets only alert, with an 8-24 h lag. They're the last line, after the policies.
- [ ] **Allowed resource types**, built-in policy `a08ec900-254a-4555-9bf5-e42af04b5c5c` ([built-in list](https://learn.microsoft.com/azure/governance/policy/samples/built-in-policies), [assignment in Bicep](https://learn.microsoft.com/azure/templates/microsoft.authorization/policyassignments))
  - `listOfResourceTypesAllowed`: `Microsoft.Web/staticSites` (+ `Microsoft.Web/staticSites/config`, `.../customDomains` if you add one), `Microsoft.DocumentDB/databaseAccounts` and its children `.../sqlDatabases`, `.../sqlDatabases/containers`, `.../sqlDatabases/containers/throughputSettings`, `.../sqlDatabases/throughputSettings`, `.../sqlRoleDefinitions`, `.../sqlRoleAssignments`, plus `Microsoft.Resources/deployments` (Bicep itself)
  - Try it with `enforcementMode: 'DoNotEnforce'` first, read the compliance results, then switch to `'Default'`.
- [ ] **Custom deny: Cosmos without free tier** `Microsoft.Authorization/policyDefinitions` ([definition structure](https://learn.microsoft.com/azure/governance/policy/concepts/definition-structure-basics))
  - `if: allOf[ type == 'Microsoft.DocumentDB/databaseAccounts', field 'Microsoft.DocumentDB/databaseAccounts/enableFreeTier' notEquals true ]`, `then: deny`
  - Check the alias exists first: `az provider show -n Microsoft.DocumentDB --expand "resourceTypes/aliases" --query "resourceTypes[?resourceType=='databaseAccounts'].aliases[].name" | grep -i free`
- [ ] **Custom deny: SWA not on Free** (recommended, same pattern): `field 'Microsoft.Web/staticSites/sku.name' notEquals 'Free'`
- [ ] (Optional) **deny autoscale**: look for an `autoscaleSettings` alias under `.../throughputSettings`. If there isn't a usable alias, rely on the Bicep and the budget.
- [ ] Failure test 5: `az storage account create -n <name> -g rg-labor-rag` must fail with `RequestDisallowedByPolicy`. Keep the output for the README.

## 2. Cosmos DB (resource group)

- [ ] **Account** `Microsoft.DocumentDB/databaseAccounts` ([Bicep reference](https://learn.microsoft.com/azure/templates/microsoft.documentdb/databaseaccounts), [free tier](https://learn.microsoft.com/azure/cosmos-db/free-tier))
  - `kind: 'GlobalDocumentDB'`, `properties.databaseAccountOfferType: 'Standard'`
  - `enableFreeTier: true`: **only settable at creation**
  - `locations`: exactly one, `failoverPriority: 0`, `isZoneRedundant: false` (zone redundancy adds cost)
  - `capabilities: [{ name: 'EnableNoSQLVectorSearch' }]`: vector search is opt-in per account ([vector search](https://learn.microsoft.com/azure/cosmos-db/nosql/vector-search))
  - `backupPolicy: { type: 'Periodic', periodicModeProperties: { backupIntervalInMinutes: 240, backupRetentionIntervalInHours: 8 } }`: the 2 free copies; no continuous backup
  - `enableAnalyticalStorage: false`, `enableMultipleWriteLocations: false`, `enableAutomaticFailover: false`
  - `disableLocalAuth: true`: no account keys at all; everything signs in with Entra ID ([RBAC](https://learn.microsoft.com/azure/cosmos-db/how-to-setup-rbac))
  - `disableKeyBasedMetadataWriteAccess: true`, `minimalTlsVersion: 'Tls12'`, `publicNetworkAccess: 'Enabled'` (private endpoints cost money)
  - `consistencyPolicy.defaultConsistencyLevel: 'Session'`
- [ ] **Database `rag`** `.../sqlDatabases`: **no** `options.throughput` (its one container has its own)
- [ ] **Container `rag/chunks`** `.../sqlDatabases/containers` ([vector policy and index](https://learn.microsoft.com/azure/cosmos-db/nosql/how-to-python-vector-index-query))
  - `options.throughput: 400` (manual, no `autoscaleSettings`)
  - `partitionKey: { paths: ['/law'], kind: 'Hash' }`
  - `vectorEmbeddingPolicy.vectorEmbeddings: [{ path: '/embedding', dataType: 'float32', distanceFunction: 'cosine', dimensions: 384 }]`
  - `indexingPolicy`: `includedPaths: [{path: '/*'}]`, `excludedPaths: [{path: '/embedding/*'}, {path: '/text/?'}, {path: '/"_etag"/?'}]`, `vectorIndexes: [{ path: '/embedding', type: 'quantizedFlat' }]`
  - Why dedicated: vector search doesn't run in a shared-throughput database. (`scripts/cosmos_local_init.py` is the same layout in Python, for the emulator.)
- [ ] **Database `ops`**: `options.throughput: 600` (manual, shared). 400 + 600 = the free 1000; never add throughput anywhere else.
- [ ] **Containers in `ops`** (no `options` of their own, so they share the 600):
  - `jobs`: partition key `/id`
  - `ratelimit`: `/id`, `defaultTtl: -1` (TTL on; each counter sets `ttl` itself) ([TTL](https://learn.microsoft.com/azure/cosmos-db/nosql/time-to-live))
  - `telemetry`: `/day`, `defaultTtl: -1`
  - `sources`: `/id`
- [ ] **Custom data-plane role for the API** `.../sqlRoleDefinitions` ([data-plane RBAC](https://learn.microsoft.com/azure/cosmos-db/nosql/security/how-to-grant-data-plane-role-based-access))
  - `type: 'CustomRole'`, `assignableScopes`: the account
  - two definitions:
    - `labor-api-read`: `Microsoft.DocumentDB/databaseAccounts/readMetadata`, `.../sqlDatabases/containers/items/read`, `.../sqlDatabases/containers/executeQuery`
    - `labor-api-ops`: `.../readMetadata`, `.../sqlDatabases/containers/items/*`, `.../sqlDatabases/containers/executeQuery` (the counters use a partial-document *patch*; check in the data-actions list whether a narrower action covers it, and if so use that instead of `items/*`)
- [ ] **Role assignments** `.../sqlRoleAssignments`
  - API service principal: `labor-api-read` at scope `<account>/dbs/rag/colls/chunks`, `labor-api-ops` at `<account>/dbs/ops`
  - CI/ingestion app: built-in **Cosmos DB Built-in Data Contributor** (`00000000-0000-0000-0000-000000000002`) at `<account>/dbs/rag` and `<account>/dbs/ops`
  - `principalId`: the service principal's **object id** (Enterprise applications), not the app (client) id

## 3. Static Web App (resource group)

- [ ] `Microsoft.Web/staticSites` ([Bicep reference](https://learn.microsoft.com/azure/templates/microsoft.web/staticsites), [plans](https://learn.microsoft.com/azure/static-web-apps/plans))
  - `sku: { name: 'Free', tier: 'Free' }`
  - no `repositoryToken`: the GitHub workflow deploys (`.github/workflows/deploy.yml`)
  - deployment authorization policy **GitHub** (OIDC, no deployment token to store): set it in Bicep if the API version you use exposes it, otherwise once in the portal (Settings -> Configuration) ([deployment authorization](https://learn.microsoft.com/azure/static-web-apps/deployment-token-management))
- [ ] **App settings** `Microsoft.Web/staticSites/config` name `appsettings` ([app settings](https://learn.microsoft.com/azure/static-web-apps/application-settings))
  - in Bicep (not secret): `COSMOS_ENDPOINT` (from the account's `documentEndpoint`), `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `LLM_PROVIDER=gemini`, `LLM_FALLBACK=groq`
  - **not** in Bicep or any committed file: `AZURE_CLIENT_SECRET`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `RATE_SALT`. Set them once from your shell: `az staticwebapp appsettings set -n <swa> --setting-names GEMINI_API_KEY=... ` (managed functions can't use Key Vault references, and Key Vault is on the never-create list).

## 4. Entra ID (portal or `az ad`, not Bicep)

- [ ] **App `labor-rag-api`** (the API's identity): a client secret with a short expiry (6-12 months; note the date in the README). Its object id goes into the role assignments.
- [ ] **App `labor-rag-ci`** (deploy + ingestion): **federated credential** for GitHub, entity type *Environment*, name `production`, repository `AhmedAsh4/egy-new-labor-rag` (subject `repo:AhmedAsh4/egy-new-labor-rag:environment:production`). No secret. ([OIDC with azure/login](https://learn.microsoft.com/azure/developer/github/connect-from-azure-openid-connect))
  - Azure RBAC: **Contributor on the resource group only** (deploys `main.bicep`), plus the Cosmos data role above for ingestion.
- [ ] GitHub repository settings -> Environments -> `production`; **variables** (not secrets, they're ids): `AZURE_CLIENT_ID` (of `labor-rag-ci`), `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `AZURE_RESOURCE_GROUP`, `COSMOS_ENDPOINT`. Optional: `E5_REVISION`, `E5_SHA256_ONNX`, `E5_SHA256_TOKENIZER` to pin the model download.

## What I'll check in review

Free tier and its one-shot nature; total RU/s exactly 1000 and nowhere autoscale; one region;
periodic backup; vector capability + policy + index; TTL on the two counters; the role split
(the API can't write `rag`); no secret in any parameter file; SWA `Free`; the policies' effect
(audit first, then deny); every Azure-specific choice with a one-line `// why:` comment.
