# Egyptian Labor Law Assistant: portfolio revamp design

Date: 2026-10-18 (Africa/Cairo)

Status: draft for user review. This document consolidates the conversational design; product implementation and the implementation plan follow written-spec review.

## 1. Intent and agreed constraints

Build a product-first portfolio piece for applied AI engineering. Employees understanding their rights are the primary users; HR practitioners and legal researchers should benefit from the same inspectable evidence. The portfolio should demonstrate domain data work, measured retrieval, controlled generation, useful product design, reliable APIs, and reproducible deployment.

The user approved the following direction:

- Egyptian labor law is the domain; the first release covers the complete published text of Law 14/2025, including its enactment provisions.
- A legal reviewer can review benchmark answers, but will not identify or certify implementing decisions or the wider source inventory.
- LangChain components handle documents, prompts, and model integration. A small LangGraph workflow handles explicit outcomes and bounded recovery inside FastAPI.
- Zero-charge exposure is mandatory. Paid billing, payment methods, prepaid inference credits, and automatic paid fallbacks are outside the authorized deployment.
- There is no existing server to reuse.

Model choices, evaluation sizes, interface details, and operating limits below are proposed defaults for this written review. They are not measured results.

## 2. Product behavior and source boundary

The product answers questions against a declared source snapshot: Law 14/2025 as published in the Official Gazette on 3 May 2025. The canonical document contains 13 enactment articles and 298 accompanying-law articles. These are 311 legal provisions, not necessarily 311 retrieval chunks.

Every generated response and source view identifies this source version. The interface must distinguish publication date, legal commencement rules, extraction date, and source-check date. An ingestion timestamp must never become a claim that the corpus contains all law currently in force.

Questions depending on implementing decisions, amendments, other legislation, or current administrative figures can receive supported statutory information with an explicit coverage gap. The assistant must not invent the absent rule. Official explanations may seed evaluation cases after inspection; they do not enter the first release's retrieval corpus.

The employee journey is: choose an example or ask a question; receive an answer, one material clarification question, a scope/evidence gap, or a technical-unavailability message; inspect citations and original Arabic passages; optionally continue the question using bounded session context. Clarification is appropriate when a missing fact changes the answer. Otherwise, explain the supported general rule and its conditions.

## 3. System architecture and ownership

```mermaid
flowchart LR
    P[Official Gazette PDF] --> I[Offline Python ingestion]
    I --> A[Versioned corpus and index artifacts]
    A --> API[FastAPI and compiled LangGraph]
    UI[React frontend on Firebase Hosting Spark] --> API
    API --> E[Cloudflare Workers AI Free embeddings]
    API --> G[Groq Free generation]
    Q[Reviewed benchmark] --> V[Offline evaluation]
    A --> V
    V --> R[Published results and failure analysis]
```

Use one repository, one Python API process, one frontend build, and immutable retrieval artifacts. Run ingestion and evaluation separately from user requests. The API owns request validation, trusted artifact loading, retrieval, generation policy, source validation, and public response construction. The frontend owns accessible presentation and browser-session conversation state.

LangGraph owns request orchestration. LangChain owns reusable document, prompt, and model components. Native FAISS and ordinary Python functions own search. Introducing LangChain does not require a vector-store migration or a second orchestration layer.

## 4. Legal data contracts and ingestion

Maintain a source manifest with instrument identity, publication details, official URL, original file SHA-256, acquisition date, declared coverage, extraction version, and reuse attribution/status. Record benchmark review separately from corpus ingestion checks.

An article record contains:

- Stable ID such as `eg-14-2025/enactment/1` or `eg-14-2025/law/1`.
- Instrument, section, original article number, book/chapter when present, PDF page references, and source URL.
- Original extracted/transcribed text, normalized retrieval text, and a traceable record of any correction.

A retrieval chunk adds its own stable ID, parent article ID, text/offset provenance, page references, and chunking version. Chunk IDs must not replace legal article numbers. LangChain `Document` metadata carries these fields; application validation enforces their schema.

The offline pipeline must:

1. Acquire the canonical PDF and verify its checksum against the source manifest.
2. Extract page text while preserving page boundaries and logical Arabic reading order. Preserve original files and extraction output. Do not apply display-oriented Arabic reshaping or bidirectional display conversion to stored retrieval text.
3. Normalize presentation forms, digit variants, and whitespace consistently for search, preserving display text and provenance. Inspect extraction against PDF pages and record corrections.
4. Parse enactment and accompanying-law articles separately. Validate that all 13 + 298 expected canonical IDs are present once, with no silent preamble loss.
5. Keep short articles intact; split long articles at paragraph, clause, or definition boundaries. Target approximately 300 embedding-model tokens with a 400-token maximum. Repeat necessary article headings and retain parent context. Split the definitions article at definition boundaries rather than attaching the entire article to every question.
6. Embed chunks offline, normalize vectors, build a native FAISS inner-product index, and validate ordered chunk/vector alignment.
7. Publish one atomic artifact set: source manifest, articles, chunks, index, and index manifest. The previous set remains available for rollback.

The index manifest records corpus/chunk hashes, ordered chunk IDs, model and exposed revision/version information, endpoint input convention, vector dimension, normalization, metric, and artifact hashes. Hosted providers may not expose a pinned model revision; record that limitation instead of inventing one.

Only trusted packaged artifacts are loaded. Keep FAISS plus JSON; do not introduce pickle-based document persistence or accept user-uploaded indexes.

## 5. Evaluation dataset and legal review

Create three distinguishable assets: the legal corpus, reviewed canonical scenarios, and derived language/robustness variants. Generated answers and benchmark reference answers are not retrieval evidence.

Start with 30 expert-reviewed scenario families: 20 development and 10 sealed evaluation families. Expansion targets 60 families with 40 development and 20 sealed families. Preserve family isolation throughout; a previously evaluated family used to guide further changes belongs in development, and a subsequent sealed evaluation needs unseen reviewed families. These are proposed review targets; unfinished expert review must remain visibly unfinished, and unreviewed cases cannot be labelled expert gold.

Cover contracts/probation, wages, working hours, leave, termination, protections, applicability exclusions, and disputes. Include cross-article exceptions, enactment/body numbering ambiguity, insufficient facts, questions requiring absent instruments, currentness questions, and adversarial instructions.

Each family records question/facts and relevant dates, topic, expected article IDs and evidence spans, required claims and exceptions, missing facts, expected action, source snapshot, reviewer/status, and split. Expected actions distinguish answer, clarification, evidence gap, and out of scope.

Deduplicate and group closely related fact patterns before assigning splits. Then create formal Arabic, Egyptian Arabic, and English variants, plus selected spelling/numeral variations. Every derivative remains in its parent's split. Re-review variations that alter legally relevant facts or the expected outcome. Report unique families separately from language-variant counts.

The reviewer checks benchmark answers against the declared source snapshot. This does not certify source extraction, current legal completeness, or the live system's every response. Ministry Q&A publications and ILO material are acquisition/case-design leads; inspect and attribute them before use.

## 6. Retrieval strategy and experiments

Retain the existing pipeline as a documented historical baseline. Its Qwen embedding endpoint and stored vectors may not be reproducible under the free-only requirement; do not publish comparisons that imply it was rerun when it was not.

The new reproducible baseline is BGE-M3 dense retrieval over the complete frozen corpus. Query and document embeddings must use the same model space, input convention, normalization, and dimension. Rebuild the entire index when embedding space or chunk text changes; dimension equality alone does not establish compatibility.

Use explicit article-reference lookup for queries naming an article. When the section is ambiguous, retrieve or present both enactment/body candidates rather than silently choosing one. Query metadata, IDs, dimensions, and finite vector values are validated.

On a continuation turn, construct the effective retrieval query deterministically from the latest question/reply and bounded recent user questions/facts, preserving the original question when responding to a clarification. Keep the latest user text first and include context only within the documented input budget. Prior assistant clarification questions can supply the missing-fact label, but previous generated legal answers never become retrieval evidence. This uses the same single embedding request and no rewrite-model call. Test both short replies such as "five years" after a leave question and an explicit change of topic. The frontend provides a new-question action that clears old case context.

Compare two retrieval configurations on development cases:

- Dense baseline: top 20 candidate chunks, with up to five passages selected within the generation context budget.
- Hybrid candidate: the same dense candidates plus a small BM25 index over the same normalized chunks, fused by reciprocal rank with a fixed constant of 60. Fuse by stable chunk ID and control overlapping near-duplicates before context selection.

Use `rank-bm25` for the lexical experiment. Dense/BM25 scores remain retrieval signals, not legal confidence percentages. Keep corpus, chunks, generation model, prompt, and context budget fixed during this comparison. Adopt hybrid only if it improves development-set required-article recall without reducing complete evidence coverage; otherwise ship dense retrieval. Record the result and failure analysis.

The current remote reranking implementation is retained as historical evidence. A new reranking service is not required for this release. Select only the measured winning retrieval configuration for production.

## 7. Models, LangChain, and inference budget

Proposed initial model configuration:

| Role | Initial implementation | Acceptance condition |
|---|---|---|
| Embeddings | Cloudflare Workers AI Free `@cf/baai/bge-m3`, called through HTTPX | Free-only access, matching offline/runtime embeddings, validated dimensions and manifest |
| Generation | Groq Free `openai/gpt-oss-120b` through `langchain-groq` | Free-only access, structured-output compatibility, acceptable reviewed Arabic/English behavior |

These are starting candidates, not established quality claims. If a candidate is unavailable or fails release gates, stop model acceptance and review a documented free-only replacement against development cases. A generation-model change requires reevaluation; an embedding-model change also requires reindexing. Runtime errors do not silently switch models/providers.

Use `langchain-core` documents/prompts and one maintained generation integration. A narrow native embedding client is appropriate for the Cloudflare endpoint. Keep Python model weights out of the deployed API.

One request may make at most one embedding request and two generation attempts total: the initial response and one structural repair. Disable nested provider/SDK retries. Generate optional related questions in the same structured response or return an empty list. There are no separate classifier, question-rewrite, evaluator-model, or follow-up-generation calls in the normal path.

Enforce a 55-second overall deadline, a 10-second embedding timeout, and up to 20 seconds per generation attempt. A repair starts only when time remains. Bound prompt/context size against the selected generator's tokenizer and limits; reserve output tokens and truncate history before dropping necessary legal evidence. An oversized evidence requirement becomes an explicit support gap, not silent loss of an essential exception. Free provider quotas can reject otherwise valid requests and are handled as technical unavailability.

## 8. LangGraph workflow and response integrity

Compile one `StateGraph` during application startup. Create fresh request state containing the question, output language, bounded history, retrieved evidence, draft, validation errors, generation-attempt count, terminal status, and timings. Keep model clients and the read-only index in runtime dependencies. `TypedDict` supplies internal typing; Pydantic validates trust boundaries.

Workflow:

1. Validate input and prepare bounded conversational context.
2. Retrieve approved evidence.
3. Ask the model for one structured outcome: `answered`, `clarification_needed`, `insufficient_evidence`, or `out_of_scope`.
4. Validate response structure, status-specific requirements, citation identity, and any quotations.
5. On a repairable structure/citation error, make at most one corrective generation using the same evidence, then validate again.
6. Construct the public response from validated fields and trusted source metadata.

Every material legal claim in any successful semantic outcome must carry citations to evidence supplied in that request, including supported partial information accompanying a clarification or coverage gap. Construct displayed legal prose from validated claim fields. Validate IDs against the retrieved source set and the corpus version. Displayed quotations must match source text under a documented whitespace normalization. Source URLs and page labels come from trusted article records, not model-generated URLs.

These checks establish source/response integrity. Whether a claim is legally supported, complete, and appropriately qualified is measured with reviewed cases; valid JSON or an existing citation is not proof.

Quota exhaustion, timeout, malformed provider responses, and exhausted validation repair are technical failures. They return a non-2xx unavailable/error result. In particular, repeated invalid citations must not become a successful claim that the law lacks an answer. Ordinary programming errors also remain errors, with a sanitized request ID for diagnosis.

Clarification ends the API request normally. The next turn provides bounded conversation context. Use request-scoped graph state without checkpoints, durable interrupts, or stored server-side chat history. Enforce a tested recursion limit alongside the explicit generation-attempt guard.

## 9. API contract and session handling

Keep `POST /ask` and the existing required `query` field. Add an explicit response-language field and optional bounded history. Proposed input limits: 2,000 characters for the current query, six history messages, 6,000 history characters total, and 32 KiB for the complete request body. Accept only user/assistant history roles. The API owns these checks even when the frontend also validates.

Successful responses contain:

- `status`: one of the four semantic outcomes above; this field governs presentation.
- `answer`: a display string for compatibility, assembled from validated content.
- `claims`: legal statements with trusted citation IDs where applicable.
- `clarification_question`: one question when required, otherwise null.
- `sources`: retrieved/cited source records with original text, article identity, pages, URL, and corpus version.
- `related_questions`: a list of up to three same-response suggestions or an empty list.
- `meta`: request ID, corpus/index versions, observed model identity, stage timings, and available usage counts.

Use normal validation errors for malformed requests, HTTP 429 for local request limits, HTTP 503 for provider unavailability/quota exhaustion, and an appropriate sanitized server error for invalid upstream output or internal failure. Do not return an HTTP 200 legal answer for a technical failure. Preserve the old string/list field types; the new semantic status takes precedence over legacy presentation.

`GET /health` is liveness. `GET /ready` checks configuration and loaded local artifacts, including index/chunk/model compatibility, without consuming provider quota. Missing or inconsistent artifacts prevent readiness.

The browser holds conversation in session-scoped storage with an explicit clear action and no cross-device persistence claim. Treat all resubmitted history as untrusted conversation, not legal evidence. Server-side citation validation uses the current request's retrieved sources only.

## 10. Frontend and portfolio experience

Use React, TypeScript, Vite, and Tailwind. Provide three primary views:

- Assistant: examples organized by employee concerns, question entry, answer/clarification/gap states, sources, and follow-up conversation.
- Law browser: search/browse the declared statute by section/article with original Arabic text, pages, and official source links; useful to employees, HR, and researchers.
- Methodology/results: audience, source boundary, architecture, reviewed-dataset methodology, actual benchmark results, representative failures, latency, and operating limits.

Use a readable evidence-focused layout: answer and source panel side by side on large screens, with accessible source expansion on mobile. Arabic UI is the default; provide English UI and answer-language controls. Set direction per passage so Arabic evidence remains readable within English answers. Label any generated translation as such and retain original Arabic evidence.

Provide keyboard-operable controls, visible focus, labelled inputs, sufficient contrast, reduced-motion behavior, and accessible status announcements. Render user/model text through safe text/Markdown components without raw HTML. Use stable message IDs rather than timestamps for component identity.

Show an honest processing state, preserve the submitted question during API cold starts, and offer retry on technical failure. Do not invent intermediate progress or display an unvalidated draft. Publish model/pipeline details in the methodology view, keeping the primary employee flow focused on useful information and its evidence.

Static examples, law browsing, and methodology remain available when inference is unavailable. Any prerecorded answer is explicitly labelled as an example with its source version. Hosting quota exhaustion can make even the static site unavailable; free hosting does not imply an uptime guarantee.

## 11. Zero-charge deployment and operations

| Component | Deployment rule |
|---|---|
| Frontend | Firebase Hosting Spark, without a Cloud Billing account; use its included domain |
| API | Render Free, without a payment method or paid workspace/resources |
| Inference | Workers AI Free and Groq Free accounts without paid plans, credits, or payment methods |
| CI | Standard free GitHub-hosted Linux runners in the public repository; no paid runners or metered add-ons |
| Data/evaluation | Local execution and versioned release artifacts within free storage allowances |

Firebase Hosting is distinct from Firebase App Hosting. GCP Cloud Run and paid Firebase Blaze billing are outside this release's deployment. A temporary GCP trial is not the long-term hosting foundation.

Render must accept no-payment signup. If verification requires a card, stop that deployment path and review a free-only replacement; do not attach a card, upgrade, or silently rewrite the runtime. Until deployment acceptance succeeds, describe the deployment as pending rather than live.

The Python image includes trusted, immutable corpus/index artifacts. Its filesystem is ephemeral; user chats and benchmark review work are not written there. Profile the packaged API with FAISS, NumPy, LangChain Core, LangGraph, and provider integration loaded. It must fit the 512 MB instance with headroom under the tested concurrency; a desired target is below 400 MiB peak RSS at two simultaneous requests. Actual deployment acceptance is required.

Use pooled asynchronous HTTP clients; do not block the event loop with synchronous provider calls. Admit at most two complete `/ask` pipelines at a time, including embedding, retrieval, generation, and validation. Reject excess work predictably without an unbounded queue, and release admission capacity on completion, failure, timeout, or cancellation. Add per-client request throttling using the trusted proxy configuration, bounded memory, and TTL cleanup. Treat this as availability protection; provider free-plan enforcement is the spending boundary.

Quota exhaustion produces an explicit unavailable response. No runtime path upgrades a plan, buys credits, or falls back to a paid service. Free-service policy changes, sleep, throttling, and withdrawal remain availability limitations. Keep local Docker execution reproducible and document recovery/redeployment from trusted artifacts.

## 12. Security, privacy, and observability

- Provider credentials stay in backend environment secrets; frontend configuration contains only public values. Check built frontend assets and repository changes for accidental secrets.
- Keep model instructions, quoted evidence, history, and the current question distinct. The workflow has no arbitrary URL fetch, code execution, file upload, or model-selected external tool access.
- Validate source provenance, request sizes, model output, and citation references at their owning boundaries. Configure explicit allowed frontend origins. CORS is not authentication.
- Ask users to avoid identifying details and explain that questions go to the selected embedding/generation providers. Publish a provider-specific data-flow notice. Verify available provider data controls before launch; do not promise universal zero retention.
- Log request IDs, stage durations, outcome/error categories, artifact/model identifiers, and available token counts. Do not log raw employee questions, history, prompts, answers, private reasoning, or full graph state by default.
- Keep hosted LangSmith tracing disabled. Public evaluation traces use synthetic/reviewed examples and sanitized inputs only. Operational request logs have a documented short retention setting.

## 13. Proof and release criteria

Use development cases to choose chunking, retrieval, prompt, and model settings. Freeze configuration before sealed evaluation. Report required-article recall at fixed cutoffs, complete-evidence coverage, expected-action agreement, required-claim/exception correctness, citation validity, language compliance, warm/cold latency, and observed provider usage. Count variant results by language while retaining the canonical family count.

The initial ten sealed families form a pilot, not a broad accuracy guarantee. Publish denominators and individual failure categories. If sealed cases influence a change, move those cases into development and obtain new unseen reviewed cases for a subsequent sealed claim. Provider/model changes require dated reevaluation; hosted inference may not reproduce identical outputs indefinitely.

Minimum release gates:

1. All 311 canonical article IDs, page provenance, unique chunk IDs, and corpus/index alignment checks pass.
2. The selected retrieval configuration has documented development results and inspected failures. Exact article queries include correct enactment/body behavior.
3. Every accepted output passes schema/citation checks. No material unsupported entitlement or missing critical exception remains unresolved on the reviewed release set. This is a bounded evaluation result, not certification of universal correctness.
4. Tests cover each semantic outcome, malformed model output, non-retrieved IDs, wrong quotations, uncited claims in gap responses, the repair/call ceiling, provider 429/timeouts, history limits, cross-request isolation, pipeline admission/rejection and capacity recovery, readiness mismatch, and legacy response field types. A retrieval-level multi-turn case verifies that a short clarification reply preserves the original question's evidence; an explicit topic change verifies context reset.
5. Playwright verifies question-to-answer/source viewing, clarification follow-up, evidence-gap display, unavailable/retry behavior, and representative Arabic/English keyboard/mobile flows using controlled API responses.
6. A measured deployment smoke check establishes memory fit, cold-start behavior, health/readiness, secret separation, allowed origins, and account free-only status. Live provider smoke calls consume free quota and are run deliberately, not on every CI event or health probe.
7. README and setup instructions work from a clean checkout. Publish a dataset card, source manifest, architecture, actual evaluation report, limitations, and a brief demo. Describe expert involvement accurately.

Use pytest for Python tests, Ruff for routine Python checks, TypeScript/build checks for the frontend, and Playwright for the selected flows. CI uses deterministic fake providers; expert/live evaluations are separate, versioned runs.

## 14. Code organization and implementation boundaries

Keep the repository focused: `src/` remains the Python application; place corpus loading/validation, retrieval, provider integration, workflow, schemas, and API wiring in modules with those responsibilities. Add `frontend/`, `tests/`, `evaluation/`, and documentation. Keep raw sources and generated artifact manifests distinct within `data/`. The implementation plan determines exact file decomposition from these responsibilities.

Use Python 3.12, a `pyproject.toml`/locked Python environment with separate runtime, ingestion, and development dependency groups, and a frontend lockfile. Runtime dependencies include FastAPI, Pydantic, HTTPX, NumPy, `faiss-cpu`, `langchain-core`, `langgraph`, and `langchain-groq`. The BM25 experiment adds `rank-bm25`; extraction/tokenization dependencies remain offline where possible. Do not add the archived `langchain-community` FAISS wrapper.

Replace the Streamlit interface after the new frontend's critical flows pass. Preserve the `/ask` request field and compatible response fields while updating clients. Correct Docker build contexts and entrypoints, supply a secret-free environment example, and retain reproducible local execution. Deploy a pinned application/artifact version so rollback restores a matched corpus/index/prompt combination.

Implementation should proceed by observable slices: corpus integrity; reviewed pilot and baseline; retrieval/model response contracts; bounded workflow/API; employee interface/source browser; free deployment and published results. This is sequencing guidance, not the implementation plan.

## 15. Material limitations for review

- Source coverage is the declared 2025 publication snapshot, with no claim of all current implementing decisions or amendments.
- Expert involvement covers benchmark cases only, and the pilot is small.
- Initial models require free-account access and reviewed evaluation before acceptance.
- Render no-payment signup and measured memory fit are external deployment acceptance conditions.
- Free quotas constrain live availability; a public demo may stop temporarily rather than incur charges.
- The interface's functional behavior is specified here; visual refinements must preserve accessibility, source visibility, and the agreed product scope.

## Sources consulted

Official documentation was checked during brainstorming on 2026-10-18. These describe current offerings, not permanent guarantees.

- [Canonical Official Gazette PDF, Egyptian Tax Authority](https://portal.eta.gov.eg/sites/default/files/2026-03/law.no_.14.of_.2025.pdf)
- [Ministry of Labour publications: Q&A acquisition leads](https://www.labour.gov.eg/ar/الإصدارات/)
- [ILO EPLex Egypt 2025: supporting case-design reference](https://eplex.ilo.org/en/country-detail?code=EGY&yr=2025)
- [LangChain documents](https://reference.langchain.com/python/langchain-core/documents/base/Document)
- [LangChain model structured output](https://docs.langchain.com/oss/python/langchain/models#structured-output)
- [ChatGroq integration](https://docs.langchain.com/oss/python/integrations/chat/groq)
- [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)
- [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
- [Groq structured outputs](https://console.groq.com/docs/structured-outputs)
- [Groq models](https://console.groq.com/docs/models)
- [Groq free-plan rate limits](https://console.groq.com/docs/rate-limits)
- [Groq billing and upgrade requirements](https://console.groq.com/docs/billing-faqs)
- [Groq data controls](https://console.groq.com/docs/your-data)
- [Cloudflare BGE-M3](https://developers.cloudflare.com/workers-ai/models/bge-m3/)
- [Cloudflare Workers AI free quotas](https://developers.cloudflare.com/workers-ai/platform/pricing/)
- [Firebase Hosting quotas](https://firebase.google.com/docs/hosting/usage-quotas-pricing)
- [Firebase pricing plans](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans)
- [Render Free limits](https://render.com/docs/free)
- [Render first deployment](https://render.com/docs/your-first-deploy)
- [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
- [Google Cloud free-program terms](https://docs.cloud.google.com/free/docs/free-cloud-features)
