import { describe, expect, it } from "vitest";
import { calculate, yearsBetween } from "../calc";
import { PLACEHOLDER_RULES as R } from "../../data/placeholder/rules";
import { defaultValues, SITUATIONS } from "../../data/situations";

const NOW = new Date("2026-12-01T00:00:00Z");

describe("placeholder calculator", () => {
  it("flags every result as placeholder while the rules are examples", () => {
    for (const s of SITUATIONS) expect(calculate(s, defaultValues(s), NOW).placeholder).toBe(true);
  });

  it("totals only counted money steps", () => {
    for (const s of SITUATIONS) {
      const r = calculate(s, defaultValues(s), NOW);
      const sum = r.steps.filter((x) => x.counted && x.unit === "egp").reduce((a, x) => a + x.value, 0);
      expect(r.total).toBeCloseTo(sum);
      expect(r.total).toBeGreaterThan(0);
    }
  });

  it("drops pay in lieu of notice when notice was given", () => {
    const base = { wage: "3000", start: "2020-01-01", end: "2022-01-01", reason: "none", leaveLeft: "0" };
    const without = calculate("fired", { ...base, notice: "no" }, NOW);
    const withNotice = calculate("fired", { ...base, notice: "yes" }, NOW);
    expect(without.total - withNotice.total).toBeCloseTo(3000 * R.noticeMonths);
  });

  it("warns on alleged misconduct", () => {
    expect(calculate("fired", { ...defaultValues("fired"), reason: "misconduct" }, NOW).warning).toBeDefined();
    expect(calculate("fired", defaultValues("fired"), NOW).warning).toBeUndefined();
  });

  it("uses the long-service leave balance", () => {
    const r = calculate("leave", { wage: "3000", start: "2010-01-01", used: "5" }, NOW);
    expect(r.summary).toEqual({ value: R.leaveDaysLongService - 5, unit: "days" });
    expect(r.total).toBeCloseTo((R.leaveDaysLongService - 5) * (3000 / R.daysPerMonth));
  });

  it("never goes negative for bad input", () => {
    const r = calculate("leave", { wage: "-5", start: "not a date", used: "999" }, NOW);
    expect(r.total).toBe(0);
    expect(r.summary?.value).toBe(0);
  });

  it("sums overtime hours", () => {
    const r = calculate("overtime", { wage: "2080", dayHours: "1", nightHours: "1", restHours: "1" }, NOW);
    expect(r.summary).toEqual({ value: 3, unit: "hours" });
    expect(r.total).toBeCloseTo(10 * (R.dayOvertimeRate + R.nightOvertimeRate + R.restDayRate));
  });

  it("measures service in years", () => {
    expect(yearsBetween("2020-01-01", "2024-01-01", NOW)).toBeCloseTo(4, 1);
    expect(yearsBetween("2024-01-01", "2020-01-01", NOW)).toBe(0);
  });
});
