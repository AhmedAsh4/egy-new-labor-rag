import { beforeEach, describe, expect, it } from "vitest";
import { remoteSearch, resetRetrievalHealth, serverHybridAvailable } from "../remoteSearch";
import type { SearchIndexData } from "../search";

const doc = (id: string, law: "14/2025" | "12/2003") => ({ id, law, kind: "article" as const, number: 1, label_ar: "", label_en: "", sections: [], text: "", len: 1 });
const INDEX: SearchIndexData = { version: 1, fingerprint: "f", k1: 1.5, b: 0.75, avgdl: 1, docs: [doc("124", "14/2025"), doc("47", "12/2003")], terms: {} };

function fakeFetch(body: unknown, status = 200, seen: { url: string; init?: RequestInit }[] = []): typeof fetch {
  return (async (url: string, init?: RequestInit) => {
    seen.push({ url, init });
    return new Response(JSON.stringify(body), { status });
  }) as unknown as typeof fetch;
}

describe("remote search", () => {
  beforeEach(() => resetRetrievalHealth());

  it("maps results onto the browser index and drops unknown ids", async () => {
    const seen: { url: string; init?: RequestInit }[] = [];
    const f = fakeFetch({ mode: "hybrid", results: [{ id: "124", law: "14/2025", score: 0.03 }, { id: "999", law: "14/2025", score: 0.02 }, { id: "47", law: "12/2003", score: 0.01 }] }, 200, seen);
    const r = await remoteSearch(INDEX, "الإجازة", 8, null, f, "/retrieval");
    expect(r.mode).toBe("hybrid");
    expect(r.hits.map((h) => h.doc.id)).toEqual(["124", "47"]);
    expect(seen[0].url).toBe("/retrieval/search");
    expect(JSON.parse(String(seen[0].init?.body))).toEqual({ query: "الإجازة", k: 8, law: null });
  });

  it("throws on an HTTP error so the caller can fall back", async () => {
    await expect(remoteSearch(INDEX, "x", 5, "14/2025", fakeFetch({}, 429), "/retrieval")).rejects.toThrow("429");
  });

  it("only offers server meaning search when the service runs hybrid", async () => {
    expect(await serverHybridAvailable(fakeFetch({ mode: "hybrid" }), "/retrieval")).toBe(true);
    resetRetrievalHealth();
    expect(await serverHybridAvailable(fakeFetch({ mode: "bm25" }), "/retrieval")).toBe(false);
    resetRetrievalHealth();
    expect(await serverHybridAvailable(fakeFetch({}, 502), "/retrieval")).toBe(false);
    expect(await serverHybridAvailable(fakeFetch({ mode: "hybrid" }), "")).toBe(false);
  });
});
