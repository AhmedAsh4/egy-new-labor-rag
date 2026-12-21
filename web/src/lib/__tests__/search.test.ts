import { describe, expect, it } from "vitest";
import { normalizeSearch, search, stem, tokenize, type SearchIndexData } from "../search";
import indexJson from "../../../public/search-index.json";
import cases from "../../../../tests/data/search_cases.json";
import normCases from "../../../../tests/data/normalize_cases.json";

const index = indexJson as unknown as SearchIndexData;

describe("keyword search", () => {
  it("normalizes Arabic like src/lexical.py", () => {
    expect(normalizeSearch("الإجـــازةُ السنويّة ١٢٤")).toBe("الاجازه السنويه 124");
    expect(stem("والاجور")).toBe("اجور");
    expect(tokenize("الإجازة السنوية")).toEqual(["اجاز", "سنو"]);
    expect(tokenize("في من على")).toEqual([]);
  });

  it("normalizes and tokenizes every shared case like Python", () => {
    for (const c of normCases as { input: string; normalized: string; tokens: string[] }[]) {
      expect(normalizeSearch(c.input), c.input).toBe(c.normalized);
      expect(tokenize(c.input), c.input).toEqual(c.tokens);
    }
  });

  it("ranks exactly like the Python index for every stored case", () => {
    for (const c of cases as { query: string; law: string | null; ids: string[]; scores: number[] }[]) {
      const hits = search(index, c.query, 5, c.law);
      expect(hits.map((h) => h.doc.id), c.query).toEqual(c.ids);
      hits.forEach((h, i) => expect(h.score).toBeCloseTo(c.scores[i], 5));
    }
  });

  it("filters by law", () => {
    const old = search(index, "مهلة الإخطار", 10, "12/2003");
    expect(old.length).toBeGreaterThan(0);
    expect(old.every((h) => h.doc.law === "12/2003")).toBe(true);
  });

  it("covers both laws in the shipped index", () => {
    const laws = new Set(index.docs.map((d) => d.law));
    expect([...laws].sort()).toEqual(["12/2003", "14/2025"]);
    expect(index.docs.length).toBe(576);
  });
});
