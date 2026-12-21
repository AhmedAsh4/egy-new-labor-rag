import { describe, expect, it } from "vitest";
import { calculate, monthsBetween } from "../calc";
import { defaultValues, SITUATIONS } from "../../data/situations";

const NOW = new Date("2026-12-01T00:00:00Z");
const money = (r: ReturnType<typeof calculate>) => r.total.toFixed(2);

describe("guided-flow calculator", () => {
  it("gives a positive total with cited articles for every default situation", () => {
    for (const s of SITUATIONS) {
      const r = calculate(s, defaultValues(s), NOW);
      expect(r.total.toNumber()).toBeGreaterThan(0);
      expect(r.articles.length).toBeGreaterThan(0);
      expect(r.parts.every((p) => p.result.steps.length > 0)).toBe(true);
    }
  });

  it("totals the parts", () => {
    for (const s of SITUATIONS) {
      const r = calculate(s, defaultValues(s), NOW);
      const sum = r.parts.reduce((a, p) => a + (p.result.amount?.toNumber() ?? 0), 0);
      expect(r.total.toNumber()).toBeCloseTo(sum, 2);
    }
  });

  it("counts service in calendar months", () => {
    expect(monthsBetween("2019-03-01", "2026-11-30", NOW)).toBe(92);
    expect(monthsBetween("2019-03-15", "2019-04-14", NOW)).toBe(0);
    expect(monthsBetween("2020-01-31", "2021-01-31", NOW)).toBe(12);
    expect(monthsBetween("bad", undefined, NOW)).toBe(0);
  });

  it("fired with no reason: art. 165 floor, notice and leave pay", () => {
    const r = calculate("fired", { wage: "6000", start: "2020-01-01", end: "2023-01-01", reason: "none", notice: "no", leaveLeft: "5" }, NOW);
    // 6000 × 2 × 3 + 6000 × 3 + 5 × 200
    expect(money(r)).toBe("55000.00");
    expect(r.isMinimum).toBe(true);
    expect(r.articles).toEqual(expect.arrayContaining(["165", "156", "164", "125"]));
    expect(r.service).toEqual({ years: 3, months: 0 });
  });

  it("drops pay in lieu of notice when notice was served", () => {
    const base = { wage: "3000", start: "2020-01-01", end: "2022-01-01", reason: "econ", leaveLeft: "0" };
    const without = calculate("fired", { ...base, notice: "no" }, NOW);
    const withNotice = calculate("fired", { ...base, notice: "yes" }, NOW);
    expect(without.total.minus(withNotice.total).toFixed(2)).toBe("9000.00");
  });

  it("economic dismissal uses art. 241 and a fixed term skips notice", () => {
    const econ = calculate("fired", { wage: "1000", start: "2015-01-01", end: "2023-01-01", reason: "econ", notice: "yes", leaveLeft: "0" }, NOW);
    expect(money(econ)).toBe("9500.00");
    expect(econ.isMinimum).toBe(false);
    const fixed = calculate("fired", { wage: "6000", start: "2019-01-01", end: "2023-07-01", reason: "fixed", notice: "no", leaveLeft: "0" }, NOW);
    expect(money(fixed)).toBe("27000.00");
    expect(fixed.articles).not.toContain("164");
    expect(fixed.assumptions.map((q) => q.id)).toContain("partial-years");
  });

  it("warns on alleged misconduct, citing art. 148", () => {
    const r = calculate("fired", { ...defaultValues("fired"), reason: "misconduct" }, NOW);
    expect(r.warnings.some((w) => w.en.includes("art. 148"))).toBe(true);
  });

  it("resigned without notice: the worker may owe the employer, kept off the total", () => {
    const r = calculate("resigned", { wage: "9000", noticeGiven: "no", unpaidDays: "10", leaveLeft: "0" }, NOW);
    expect(money(r)).toBe("3000.00");
    expect(r.warnings).toHaveLength(1);
    expect(r.assumptions.map((q) => q.id)).toContain("worker-short-notice");
    const served = calculate("resigned", { wage: "9000", noticeGiven: "yes", unpaidDays: "10", leaveLeft: "0" }, NOW);
    expect(served.warnings).toHaveLength(0);
  });

  it("annual leave follows age and service", () => {
    const young = calculate("leave", { wage: "9000", start: "2022-12-01", used: "6", age: "30" }, NOW);
    expect(young.summary).toEqual({ value: 15, unit: "days" }); // 21 − 6
    expect(money(young)).toBe("4500.00");
    const older = calculate("leave", { wage: "9000", start: "2022-12-01", used: "6", age: "51" }, NOW);
    expect(older.summary?.value).toBe(24); // 30 − 6
    const first = calculate("leave", { wage: "9000", start: "2026-03-01", used: "0", age: "30" }, NOW);
    expect(first.summary?.value).toBe(11.25); // 15 × 9 ÷ 12
  });

  it("overtime is a minimum with the hourly-wage assumption", () => {
    const r = calculate("overtime", { wage: "10000", dayHours: "10", nightHours: "3", restDays: "1", holidayDays: "2" }, NOW);
    expect(money(r)).toBe("2441.67");
    expect(r.isMinimum).toBe(true);
    expect(r.assumptions.map((q) => q.id)).toEqual(["hourly-wage"]);
  });

  it("treats blank or bad numbers as zero", () => {
    const r = calculate("overtime", { wage: "abc", dayHours: "", nightHours: "-3", restDays: "0", holidayDays: "0" }, NOW);
    expect(money(r)).toBe("0.00");
  });
});
