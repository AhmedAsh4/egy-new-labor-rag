/**
 * Turns the guided-flow answers into Law 14/2025 calculations.
 *
 * The rules themselves live in lib/law (a port of src/calculators, checked
 * against the Python fixtures). This file only maps form fields to calculator
 * inputs and gathers the parts into one result for the page.
 */

import type { Bi } from "../i18n/strings";
import type { FormValues, Situation } from "../data/situations";
import {
  annualLeave,
  articlesOf,
  Dec,
  endOfService,
  leavePay,
  notice,
  overtime,
  wagesDue,
  type CalcResult as LawResult,
  type EndCase,
  type OpenQuestion,
} from "./law";

export type Unit = "egp" | "years" | "days" | "hours";

export interface Part {
  title: Bi;
  result: LawResult;
}

export interface Outcome {
  parts: Part[];
  /** Sum of the parts' amounts, in EGP. */
  total: Dec;
  /** True when any part is a legal floor, so the total is "at least". */
  isMinimum: boolean;
  /** Secondary figure shown under the total (e.g. leave days left). */
  summary?: { value: number; unit: Unit };
  /** Length of service used, when the situation needs one. */
  service?: { years: number; months: number };
  warnings: Bi[];
  /** Rules chosen where the law is silent. */
  assumptions: OpenQuestion[];
  /** Readings of the law worth checking. */
  checks: OpenQuestion[];
  notes: Bi[];
  /** Every article cited, sorted. */
  articles: string[];
}

const L = (ar: string, en: string): Bi => ({ ar, en });

/** A non-negative number from a form field, as a string the calculators accept. */
export function num(values: FormValues, id: string): string {
  const n = Number.parseFloat(values[id] ?? "");
  return Number.isFinite(n) && n > 0 ? String(n) : "0";
}

/** Whole calendar months from start to end (or now). */
export function monthsBetween(start: string | undefined, end: string | undefined, now: Date): number {
  const a = new Date(start ?? "");
  const b = end ? new Date(end) : now;
  if (Number.isNaN(a.getTime()) || Number.isNaN(b.getTime())) return 0;
  let m = (b.getUTCFullYear() - a.getUTCFullYear()) * 12 + (b.getUTCMonth() - a.getUTCMonth());
  if (b.getUTCDate() < a.getUTCDate()) m -= 1;
  return Math.max(0, m);
}

const END_CASE: Record<string, EndCase> = { none: "unlawful_dismissal", misconduct: "unlawful_dismissal", econ: "economic", fixed: "fixed_term_employer" };

export function calculate(situation: Situation, values: FormValues, now: Date = new Date()): Outcome {
  const parts: Part[] = [];
  const warnings: Bi[] = [];
  const wage = num(values, "wage");
  const daily = Dec.of(wage).div(30);
  let summary: Outcome["summary"];
  let service: Outcome["service"];

  const leavePart = () => {
    const days = num(values, "leaveLeft");
    if (days !== "0") parts.push({ title: L("مقابل رصيد الإجازة", "Pay for unused leave"), result: leavePay({ days, daily_wage: daily }) });
  };

  switch (situation) {
    case "fired": {
      const months = monthsBetween(values.start, values.end, now);
      service = { years: Math.floor(months / 12), months: months % 12 };
      const reason = values.reason ?? "none";
      const endCase = END_CASE[reason] ?? "unlawful_dismissal";
      parts.push({
        title: endCase === "economic" ? L("تعويض الإنهاء لأسباب اقتصادية", "Economic termination award") : endCase === "fixed_term_employer" ? L("تعويض إنهاء العقد محدد المدة", "Fixed-term termination award") : L("تعويض الإنهاء بدون سبب مشروع", "Unlawful dismissal compensation"),
        result: endOfService({ monthly_wage: wage, service_years: service.years, service_months: service.months, case: endCase }),
      });
      if (endCase !== "fixed_term_employer") {
        parts.push({
          title: L("بدل مهلة الإخطار", "Pay in lieu of notice"),
          result: notice({ monthly_wage: wage, ended_by: "employer", notice_served_months: values.notice === "yes" ? 3 : 0 }),
        });
      }
      leavePart();
      if (reason === "misconduct") {
        warnings.push(
          L(
            "الحساب ده بيفترض إن الخطأ الجسيم ما اتثبتش. الفصل مش جايز إلا لخطأ جسيم، والمحكمة العمالية بس هي اللي بتوقع جزاء الفصل (مادة ١٤٨). لو اتثبت، ممكن مايكونش فيه تعويض.",
            "This assumes the alleged misconduct is not proven. Dismissal is allowed only for serious misconduct and only the labour court can order it (art. 148); if it is proven, no compensation may be due.",
          ),
        );
      }
      if (reason === "none") {
        warnings.push(L("بيفترض إن الإنهاء من غير سبب مشروع؛ المحكمة هي اللي بتحكم في ده.", "Assumes the dismissal had no lawful reason; the court decides that."));
      }
      break;
    }
    case "resigned": {
      const days = num(values, "unpaidDays");
      if (days !== "0") parts.push({ title: L("أجر أيام ما اتقبضتش", "Wages not yet paid"), result: wagesDue({ monthly_wage: wage, days }) });
      const n = notice({ monthly_wage: wage, ended_by: "worker", notice_served_months: values.noticeGiven === "yes" ? 3 : 0 });
      parts.push({ title: L("مهلة الإخطار", "Notice"), result: n });
      leavePart();
      const owed = n.extra.owed_by_worker;
      if (owed && !owed.isZero()) {
        warnings.push(
          L(
            `ما كملتش مهلة الإخطار، فممكن صاحب العمل يطالبك بحوالي ${owed.toNumber().toLocaleString("ar-EG")} جنيه (افتراض). المبلغ ده مش مخصوم من الإجمالي.`,
            `You didn't serve the notice, so the employer may claim about EGP ${owed.toNumber().toLocaleString("en-US")} from you (assumption). It is not taken off the total.`,
          ),
        );
      }
      break;
    }
    case "leave": {
      const months = monthsBetween(values.start, undefined, now);
      service = { years: Math.floor(months / 12), months: months % 12 };
      const r = annualLeave({ service_years: Dec.of(months).div(12), age: num(values, "age"), days_taken: num(values, "used"), daily_wage: daily });
      parts.push({ title: L("رصيد الإجازة السنوية", "Annual leave"), result: r });
      const left = r.extra.remaining_days;
      if (left) summary = { value: left.toNumber(), unit: "days" };
      break;
    }
    case "overtime": {
      parts.push({
        title: L("أجر الساعات الإضافية", "Overtime pay"),
        result: overtime({
          monthly_wage: wage,
          day_hours: num(values, "dayHours"),
          night_hours: num(values, "nightHours"),
          rest_days_worked: num(values, "restDays"),
          holiday_days_worked: num(values, "holidayDays"),
        }),
      });
      break;
    }
  }

  const seen = new Set<string>();
  const questions = parts.flatMap((p) => p.result.openQuestions).filter((q) => !seen.has(q.id) && seen.add(q.id));
  const noteSeen = new Set<string>();
  const notes = parts.flatMap((p) => p.result.notes).filter((n) => !noteSeen.has(n.en) && noteSeen.add(n.en));
  return {
    parts,
    total: parts.reduce((sum, p) => sum.plus(p.result.amount ?? Dec.ZERO), Dec.ZERO),
    isMinimum: parts.some((p) => p.result.isMinimum),
    summary,
    service,
    warnings,
    assumptions: questions.filter((q) => q.kind === "assumption"),
    checks: questions.filter((q) => q.kind === "check"),
    notes,
    articles: articlesOf({ steps: parts.flatMap((p) => p.result.steps) }),
  };
}
