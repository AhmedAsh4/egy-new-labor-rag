import type { Bi } from "../i18n/strings";
import { PLACEHOLDER_RULES as R } from "../data/placeholder/rules";
import type { FormValues, Situation } from "../data/situations";
import { formatNumber } from "./format";

export type Unit = "egp" | "years" | "days" | "hours";

export interface Step {
  label: Bi;
  value: number;
  unit: Unit;
  /** Short explanation of how the value was reached. */
  why?: Bi;
  /** Quantity the step multiplies, shown before `why` (e.g. "10 hours"). */
  qty?: { value: number; unit: Unit };
  /** Whether the value adds to the total. */
  counted: boolean;
}

export interface CalcResult {
  steps: Step[];
  total: number;
  /** Secondary figure shown under the total (e.g. remaining days). */
  summary?: { value: number; unit: Unit };
  warning?: Bi;
  /** True while the rules in data/placeholder/rules.ts are examples. */
  placeholder: boolean;
}

const MS_PER_YEAR = 365.25 * 24 * 60 * 60 * 1000;

export function num(values: FormValues, id: string): number {
  const n = Number.parseFloat(values[id] ?? "");
  return Number.isFinite(n) && n > 0 ? n : 0;
}

export function yearsBetween(start: string | undefined, end: string | undefined, now: Date): number {
  const a = Date.parse(start ?? "");
  const b = end ? Date.parse(end) : now.getTime();
  if (Number.isNaN(a) || Number.isNaN(b)) return 0;
  return Math.max(0, (b - a) / MS_PER_YEAR);
}

const L = (ar: string, en: string): Bi => ({ ar, en });
/** Number written with Arabic-Indic digits, for Arabic explanations. */
const a = (n: number) => formatNumber("ar", n, 2);

/**
 * Works out an example result for a situation.
 * PLACEHOLDER: every rule used here comes from data/placeholder/rules.ts and is
 * not taken from the law.
 */
export function calculate(situation: Situation, values: FormValues, now: Date = new Date()): CalcResult {
  const steps: Step[] = [];
  const add = (step: Omit<Step, "counted">, counted = true) => steps.push({ ...step, counted });
  const wage = num(values, "wage");
  const daily = wage / R.daysPerMonth;
  const dailyStep = () =>
    add({ label: L("الأجر اليومي", "Daily wage"), value: daily, unit: "egp", why: L(`الأجر الشهري ÷ ${a(R.daysPerMonth)}`, `monthly wage ÷ ${R.daysPerMonth}`) }, false);
  const leaveValueStep = (days: number) =>
    add({ label: L("قيمة الإجازة المتبقية", "Unused leave value"), value: days * daily, unit: "egp", qty: { value: days, unit: "days" }, why: L("× الأجر اليومي", "× daily wage") });

  let summary: CalcResult["summary"];
  let warning: Bi | undefined;

  switch (situation) {
    case "fired": {
      const years = yearsBetween(values.start, values.end, now);
      add({ label: L("مدة الخدمة", "Length of service"), value: years, unit: "years" }, false);
      dailyStep();
      add({
        label: L("تعويض إنهاء الخدمة", "Termination compensation"),
        value: wage * R.compensationMonthsPerYear * years,
        unit: "egp",
        why: L(`${a(R.compensationMonthsPerYear)} شهر عن كل سنة (قاعدة مثال)`, `${R.compensationMonthsPerYear} months per year (example rule)`),
      });
      const noticeGiven = values.notice === "yes";
      add({
        label: L("بدل مهلة الإخطار", "Pay in lieu of notice"),
        value: noticeGiven ? 0 : wage * R.noticeMonths,
        unit: "egp",
        why: noticeGiven
          ? L("اتبلغت، فمفيش بدل (مثال)", "notice was given, so none (example)")
          : L(`${a(R.noticeMonths)} شهر لو ما اتبلغتش (قاعدة مثال)`, `${R.noticeMonths} months if no notice (example rule)`),
      });
      leaveValueStep(num(values, "leaveLeft"));
      if (values.reason === "misconduct") {
        warning = L(
          "لو صاحب العمل بيقول إن فيه خطأ جسيم، النتيجة ممكن تتغير حسب الإثبات. اسأل المساعد تحت عن التفاصيل.",
          "If the employer claims serious misconduct, the result can change depending on proof. Ask the assistant below for details.",
        );
      }
      break;
    }
    case "resigned": {
      dailyStep();
      const unpaid = num(values, "unpaidDays");
      add({ label: L("أجر أيام ما اتقبضتش", "Unpaid days"), value: unpaid * daily, unit: "egp", qty: { value: unpaid, unit: "days" }, why: L("× الأجر اليومي", "× daily wage") });
      leaveValueStep(num(values, "leaveLeft"));
      if (values.noticeGiven === "no") {
        warning = L(
          "ما قدمتش إخطار؟ ممكن صاحب العمل يطالب بتعويض. ده هيتوضح في الحساب الحقيقي.",
          "No written notice? The employer may claim compensation. The real calculation will cover this.",
        );
      }
      break;
    }
    case "leave": {
      const years = yearsBetween(values.start, undefined, now);
      const entitlement = years >= R.longServiceYears ? R.leaveDaysLongService : R.leaveDays;
      const remaining = Math.max(0, entitlement - num(values, "used"));
      add({ label: L("مدة الخدمة", "Length of service"), value: years, unit: "years" }, false);
      add(
        {
          label: L("رصيد الإجازة السنوي", "Yearly leave balance"),
          value: entitlement,
          unit: "days",
          why: L(
            `${R.leaveDays} يوم، أو ${R.leaveDaysLongService} بعد ${R.longServiceYears} سنين (قاعدة مثال)`,
            `${R.leaveDays} days, or ${R.leaveDaysLongService} after ${R.longServiceYears} years (example rule)`,
          ),
        },
        false,
      );
      add({ label: L("الأيام المتبقية", "Days left"), value: remaining, unit: "days", why: L("الرصيد − اللي اتاخد", "balance − days taken") }, false);
      dailyStep();
      leaveValueStep(remaining);
      summary = { value: remaining, unit: "days" };
      break;
    }
    case "overtime": {
      const hourly = wage / R.hoursPerMonth;
      add({ label: L("أجر الساعة", "Hourly wage"), value: hourly, unit: "egp", why: L(`الأجر الشهري ÷ ${a(R.hoursPerMonth)} ساعة (مثال)`, `monthly wage ÷ ${R.hoursPerMonth} hours (example)`) }, false);
      const hours = (id: string, label: Bi, rate: number) => {
        const h = num(values, id);
        add({ label, value: h * hourly * rate, unit: "egp", qty: { value: h, unit: "hours" }, why: L(`× أجر الساعة × ${a(rate)} (مثال)`, `× hourly × ${rate} (example)`) });
        return h;
      };
      const total =
        hours("dayHours", L("ساعات النهار", "Daytime hours"), R.dayOvertimeRate) +
        hours("nightHours", L("ساعات الليل", "Night hours"), R.nightOvertimeRate) +
        hours("restHours", L("ساعات يوم الراحة", "Rest-day hours"), R.restDayRate);
      summary = { value: total, unit: "hours" };
      break;
    }
  }

  const total = steps.filter((s) => s.counted && s.unit === "egp").reduce((sum, s) => sum + s.value, 0);
  return { steps, total, summary, warning, placeholder: R.placeholder };
}
