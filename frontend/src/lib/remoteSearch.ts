/**
 * Client for the retrieval service (`src/retrieval_service.py`, `POST /search`).
 *
 * Set VITE_RETRIEVAL_URL (e.g. "/retrieval" behind the Compose gateway) to use
 * it. The service runs BM25 + multilingual-e5-small + RRF on the server, so the
 * meaning toggle works without downloading the ~120 MB model. When it is not
 * configured, not in hybrid mode, or a request fails, the Search tab falls back
 * to the in-browser model (lib/hybrid.ts) and then to in-browser BM25.
 */
import type { SearchHit, SearchIndexData } from "./search";

const BASE = (import.meta.env.VITE_RETRIEVAL_URL ?? "").trim().replace(/\/+$/, "");
const TIMEOUT_MS = 10_000;

export const retrievalConfigured = BASE.length > 0;

interface RemoteResult {
  id: string;
  law: string;
  score: number;
}

export interface RemoteSearch {
  mode: "hybrid" | "bm25";
  hits: SearchHit[];
}

let health: Promise<boolean> | null = null;

/** True when the service answers and runs hybrid search; cached, and retried after a failure. */
export function serverHybridAvailable(fetcher: typeof fetch = fetch, base = BASE): Promise<boolean> {
  if (!base) return Promise.resolve(false);
  health ??= fetcher(`${base}/health`, { signal: AbortSignal.timeout(TIMEOUT_MS) })
    .then((r) => (r.ok ? r.json() : null))
    .then((h: { mode?: string } | null) => h?.mode === "hybrid")
    .catch(() => false);
  void health.then((ok) => {
    if (!ok) health = null;
  });
  return health;
}

/** Ranked hits from the service, resolved to the browser index's documents (unknown ids are dropped). */
export async function remoteSearch(index: SearchIndexData, query: string, k: number, law: string | null, fetcher: typeof fetch = fetch, base = BASE): Promise<RemoteSearch> {
  const res = await fetcher(`${base}/search`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query: query.slice(0, 500), k: Math.min(Math.max(k, 1), 20), law }),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!res.ok) throw new Error(`retrieval: HTTP ${res.status}`);
  const data = (await res.json()) as { mode: "hybrid" | "bm25"; results: RemoteResult[] };
  const byId = new Map(index.docs.map((d) => [`${d.law}|${d.id}`, d]));
  const hits = data.results.flatMap((r) => {
    const doc = byId.get(`${r.law}|${r.id}`);
    return doc ? [{ doc, score: r.score }] : [];
  });
  return { mode: data.mode, hits };
}

/** For tests. */
export function resetRetrievalHealth(): void {
  health = null;
}
