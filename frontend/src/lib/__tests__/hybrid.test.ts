import { describe, expect, it } from "vitest";
import { denseSearch, hybridSearch, parseDense, rrf, type DenseData } from "../hybrid";
import { search, type SearchIndexData } from "../search";
import indexJson from "../../../public/search-index.json";
import raw from "../../../../tests/data/hybrid_cases.json";

const index = indexJson as unknown as SearchIndexData;
const cases = raw as unknown as {
  rrf: { rankings: string[][]; fused: [string, number][] }[];
  dense: DenseData;
  queries: { query: string; law: string | null; vector: number[]; dense_ids: string[]; hybrid: [string, number][] }[];
};
const dense = parseDense(cases.dense);

describe("hybrid search (BM25 + dense, RRF)", () => {
  it("fuses rankings like src/hybrid.py", () => {
    for (const c of cases.rrf) {
      const got = rrf(c.rankings);
      expect(got.map(([id]) => id)).toEqual(c.fused.map(([id]) => id));
      got.forEach(([, s], i) => expect(s).toBeCloseTo(c.fused[i][1], 11));
    }
  });

  it("decodes the int8 vectors", () => {
    expect(new Set(dense.parents).size).toBe(index.docs.length);
    expect(dense.ids.length).toBeGreaterThan(index.docs.length); // long articles are split
    expect(dense.vectors.length).toBe(dense.ids.length * dense.dimensions);
    expect(Math.max(...Array.from(dense.vectors, Math.abs))).toBe(127);
  });

  it("ranks dense and hybrid results exactly like Python for every stored case", () => {
    for (const c of cases.queries) {
      expect(denseSearch(dense, c.vector, 10, c.law).map((h) => h.id), c.query).toEqual(c.dense_ids);
      const hits = hybridSearch(index, dense, c.query, c.vector, 5, c.law);
      expect(hits.map((h) => h.doc.id), c.query).toEqual(c.hybrid.map(([id]) => id));
      hits.forEach((h, i) => expect(h.score).toBeCloseTo(c.hybrid[i][1], 11));
      if (c.law) expect(hits.every((h) => h.doc.law === c.law)).toBe(true);
    }
  });

  it("dedupes sub-chunks back to their article", () => {
    for (const c of cases.queries) {
      const ids = denseSearch(dense, c.vector, 50, c.law).map((h) => h.id);
      expect(new Set(ids).size).toBe(ids.length);
      expect(ids.some((id) => id.includes("#"))).toBe(false);
    }
  });

  it("falls back to BM25 without vectors or a query vector", () => {
    const q = "الإجازة السنوية";
    const bm25 = search(index, q, 5).map((h) => h.doc.id);
    expect(hybridSearch(index, null, q, [1], 5).map((h) => h.doc.id)).toEqual(bm25);
    expect(hybridSearch(index, dense, q, null, 5).map((h) => h.doc.id)).toEqual(bm25);
  });

  it("rejects a query of the wrong size", () => {
    expect(() => denseSearch(dense, [1, 2, 3])).toThrow(/dimensions/);
  });
});
