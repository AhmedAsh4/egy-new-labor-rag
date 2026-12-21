/**
 * The /stats page's data: request metrics the Azure API keeps in Cosmos (ops/telemetry)
 * in place of Application Insights, which can't promise $0. See src/cloud/telemetry.py.
 */
export interface Window {
  questions: number;
  answered: number;
  abstained: number;
  busy: number;
  rate_limited: number;
  searches: number;
  latency_ms_p50: number | null;
  latency_ms_p95: number | null;
  providers: Record<string, number>;
}

export interface Stats {
  generated_at: string;
  last_24h: Window;
  last_7d: Window;
}

const BASE = (import.meta.env.VITE_API_URL ?? "").trim().replace(/\/+$/, "");
export const statsConfigured = BASE.length > 0;

export async function fetchStats(fetcher: typeof fetch = fetch, base = BASE): Promise<Stats> {
  const res = await fetcher(`${base}/stats`, { signal: AbortSignal.timeout(15_000) });
  if (!res.ok) throw new Error(`/stats returned ${res.status}`);
  const d = (await res.json()) as Partial<Stats>;
  if (!d.last_24h || !d.last_7d) throw new Error("/stats returned no data");
  return d as Stats;
}
