import { describe, expect, it } from "vitest";
import { ask, parseAskResponse } from "../api";

describe("/ask client", () => {
  it("parses the FastAPI response shape", () => {
    expect(parseAskResponse({ answer: "x", related_questions: ["a", "", 3, "b", "c", "d"] })).toEqual({
      answer: "x",
      relatedQuestions: ["a", "b", "c"],
      stub: false,
    });
  });

  it("rejects an empty answer", () => {
    expect(() => parseAskResponse({ answer: "  " })).toThrow();
    expect(() => parseAskResponse(null)).toThrow();
  });

  it("returns a labelled placeholder reply when no API URL is set", async () => {
    const r = await ask("q", "ctx", "en");
    expect(r.stub).toBe(true);
    expect(r.answer).toMatch(/placeholder/i);
  });
});
