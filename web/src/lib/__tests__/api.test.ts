import { describe, expect, it } from "vitest";
import { ask, parseAskResponse, parseNotice } from "../api";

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

  it("shows the server's busy or limit message instead of failing", () => {
    expect(parseNotice({ detail: "The demo is busy", answer: "الديمو عليه ضغط" })).toEqual({
      answer: "الديمو عليه ضغط",
      relatedQuestions: [],
      stub: false,
      notice: true,
    });
    expect(parseNotice({ detail: "You've asked a lot this hour" })?.answer).toBe("You've asked a lot this hour");
    expect(parseNotice({})).toBeNull();
    expect(parseNotice(null)).toBeNull();
  });
});
