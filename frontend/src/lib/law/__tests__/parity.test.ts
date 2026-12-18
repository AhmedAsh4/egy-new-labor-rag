/**
 * Python/TypeScript parity: replays tests/data/calc_cases.json, recorded from
 * src/calculators by scripts/build_calc_fixtures.py, through the TS port.
 */
import { describe, expect, it } from "vitest";
import rawCases from "../../../../../tests/data/calc_cases.json";
import { annualLeave, articlesOf, endOfService, leavePay, notice, overtime, wagesDue, type CalcResult } from "..";

type Case = {
  fn: string;
  args: Record<string, unknown>;
  expected: {
    amount: string | null;
    is_minimum: boolean;
    articles: string[];
    open_questions: string[];
    steps: { articles: string[]; amount: string | null }[];
    extra: Record<string, string | null>;
  };
};

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const cases = rawCases as unknown as Case[];

const FNS: Record<string, (a: any) => CalcResult> = {
  end_of_service: endOfService,
  notice,
  annual_leave: annualLeave,
  leave_pay: leavePay,
  overtime,
  wages_due: wagesDue,
};

describe("TS calculators match the Python fixtures", () => {
  for (const [i, c] of cases.entries()) {
    it(`${i}: ${c.fn}(${JSON.stringify(c.args)})`, () => {
      const r = FNS[c.fn](c.args);
      const e = c.expected;
      expect(r.amount?.toFixed(2) ?? null).toBe(e.amount);
      expect(r.isMinimum).toBe(e.is_minimum);
      expect(articlesOf(r)).toEqual(e.articles);
      expect(r.openQuestions.map((q) => q.id)).toEqual(e.open_questions);
      expect(r.steps.map((s) => ({ articles: s.articles, amount: s.amount?.toFixed(2) ?? null }))).toEqual(e.steps);
      const extra = Object.fromEntries(Object.entries(r.extra).map(([k, v]) => [k, v == null ? null : v.toNumber()]));
      expect(extra).toEqual(Object.fromEntries(Object.entries(e.extra).map(([k, v]) => [k, v == null ? null : Number(v)])));
    });
  }

  it("covers every calculator", () => {
    expect(new Set(cases.map((c) => c.fn))).toEqual(new Set(Object.keys(FNS)));
  });
});
