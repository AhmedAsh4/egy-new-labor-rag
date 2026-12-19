/**
 * Shared types for the Law 14/2025 calculators: a TypeScript port of
 * src/calculators/common.py. Keep the two in step: the ids, kinds and articles
 * of OPEN_QUESTIONS must match, and tests/data/calc_cases.json (built from
 * Python) is replayed by __tests__/parity.test.ts.
 *
 * This is a portfolio demo, not legal advice: the assumptions are reasonable
 * readings where the law is silent, not settled law.
 */

import type { Bi } from "../../i18n/strings";
import { Dec } from "./decimal";

export const LAW = "14/2025";

export interface OpenQuestion {
  id: string;
  /** assumption: the law is silent and a rule was chosen; check: a reading to verify. */
  kind: "assumption" | "check";
  articles: string[];
  text: Bi;
}

export interface Step {
  text: Bi;
  articles: string[];
  amount: Dec | null;
}

export interface CalcResult {
  /** EGP owed to the worker; null when the inputs don't give a figure. */
  amount: Dec | null;
  steps: Step[];
  openQuestions: OpenQuestion[];
  notes: Bi[];
  /** True where the law sets a floor ("لا يقل عن"). */
  isMinimum: boolean;
  extra: Record<string, Dec | null>;
}

const articleKey = (a: string): [number, number] => (a.startsWith("issuance-") ? [0, Number(a.split("-")[1])] : [1, Number(a)]);

/** Articles cited by any step, sorted like Python's `CalcResult.articles`. */
export function articlesOf(r: Pick<CalcResult, "steps">): string[] {
  const seen: string[] = [];
  for (const s of r.steps) for (const a of s.articles) if (!seen.includes(a)) seen.push(a);
  return seen.sort((x, y) => {
    const [a1, a2] = articleKey(x);
    const [b1, b2] = articleKey(y);
    return a1 - b1 || a2 - b2;
  });
}

export function result(amount: Dec | null, steps: Step[], openQuestions: OpenQuestion[] = [], notes: Bi[] = [], extra: CalcResult["extra"] = {}, isMinimum = false): CalcResult {
  return { amount, steps, openQuestions, notes, extra, isMinimum };
}

export const step = (en: string, ar: string, articles: string[] = [], amount: Dec | null = null): Step => ({ text: { en, ar }, articles, amount });

const fmtEn = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const fmtAr = new Intl.NumberFormat("ar-EG", { maximumFractionDigits: 2 });
/** A number for step text, in each language's digits. */
export const nEn = (d: Dec | number) => fmtEn.format(typeof d === "number" ? d : d.toNumber());
export const nAr = (d: Dec | number) => fmtAr.format(typeof d === "number" ? d : d.toNumber());

const Q = (id: string, kind: OpenQuestion["kind"], articles: string[], en: string, ar: string): OpenQuestion => ({ id, kind, articles, text: { en, ar } });

export const OPEN_QUESTIONS: Record<string, OpenQuestion> = Object.fromEntries(
  [
    Q(
      "wage-basis",
      "check",
      ["1"],
      "Which wage counts (basic only, or with variable parts, art. 1) is not settled; the calculation uses the wage you entered.",
      "أي أجر يتحسب (الأساسي بس ولا الشامل، مادة ١) مش محسوم؛ الحساب بيستخدم الأجر اللي دخلته.",
    ),
    Q(
      "daily-wage",
      "check",
      ["2"],
      "Daily wage = monthly wage ÷ 30, from art. 2 (a month is 30 days unless agreed otherwise).",
      "الأجر اليومي = الأجر الشهري ÷ ٣٠، من المادة ٢ (الشهر ٣٠ يوم ما لم يتفق على غير ذلك).",
    ),
    Q(
      "hourly-wage",
      "assumption",
      ["2", "117", "121"],
      "Assumption: hourly wage = monthly wage ÷ 30 ÷ 8. The law bases overtime on the hourly wage but gives no way to work it out; we use the 30-day month (art. 2) and the 8-hour day (art. 117).",
      "افتراض: أجر الساعة = الأجر الشهري ÷ ٣٠ ÷ ٨. القانون بيحسب الإضافي على أجر الساعة من غير ما يقول يتحسب إزاي؛ استخدمنا الشهر ٣٠ يوم (مادة ٢) واليوم ٨ ساعات (مادة ١١٧).",
    ),
    Q(
      "partial-years",
      "assumption",
      ["154", "165", "172", "241"],
      "Assumption: a partial year of service counts pro rata (4 years 6 months = 4.5 years). The law doesn't say.",
      "افتراض: كسر السنة بيتحسب بنسبته (٤ سنين و٦ شهور = ٤٫٥ سنة). القانون ما قالش.",
    ),
    Q(
      "art154-scope",
      "check",
      ["154"],
      "Art. 154 (one month per year when the employer ends a fixed-term contract) is applied to every fixed-term contract, not only those over five years.",
      "المادة ١٥٤ (أجر شهر عن كل سنة لما صاحب العمل ينهي العقد محدد المدة) متطبقة على كل العقود محددة المدة، مش بس اللي أكتر من ٥ سنين.",
    ),
    Q(
      "art165-minimum",
      "check",
      ["165", "168"],
      "Art. 165 sets a floor of two months per year; the court sets the actual compensation.",
      "المادة ١٦٥ بتحط حد أدنى شهرين عن كل سنة؛ المحكمة هي اللي بتحدد التعويض الفعلي.",
    ),
    Q(
      "art241-scope",
      "check",
      ["236", "241"],
      "Art. 241's one month per year (1.5 after five years) is applied to every termination for economic reasons.",
      "شهر عن كل سنة (وشهر ونص بعد خمس سنين) في المادة ٢٤١ متطبق على كل إنهاء لأسباب اقتصادية.",
    ),
    Q(
      "art172-insurance",
      "check",
      ["172"],
      "The after-60 award applies only to periods with no social-insurance old-age rights.",
      "مكافأة ما بعد الستين بتستحق بس عن المدد اللي مالهاش حقوق في تأمين الشيخوخة.",
    ),
    Q(
      "leave-first-year",
      "assumption",
      ["124"],
      "Assumption: for 6 to 12 months of service, leave = 15 days × months ÷ 12. Art. 124 says 'in proportion to the period served' without saying of what.",
      "افتراض: لمدة خدمة من ٦ لـ ١٢ شهر، الإجازة = ١٥ يوم × الشهور ÷ ١٢. المادة ١٢٤ بتقول «بنسبة المدة» من غير ما تحدد نسبة من إيه.",
    ),
    Q(
      "leave-year",
      "check",
      ["124"],
      "'From the second year' (21 days) is read as one full year of service or more.",
      "«اعتبارًا من السنة الثانية» (٢١ يوم) متفسرة إنها سنة خدمة كاملة أو أكتر.",
    ),
    Q(
      "leave-50",
      "check",
      ["124"],
      "30 days for a worker over fifty is read as age above 50 today, whatever the length of service.",
      "الـ ٣٠ يوم لمن تجاوز الخمسين متفسرة إنها السن فوق ٥٠ دلوقتي، مهما كانت مدة الخدمة.",
    ),
    Q(
      "rest-day-pay",
      "check",
      ["120", "121"],
      "Work on the weekly rest day is read as one extra day's wage on top of the paid rest day, plus a day off.",
      "الشغل في يوم الراحة متفسر إنه أجر يوم زيادة فوق أجر يوم الراحة، ويوم تاني بداله.",
    ),
    Q(
      "worker-short-notice",
      "assumption",
      ["161", "164"],
      "Assumption (low confidence): a worker who leaves without serving the notice may owe the employer their wage for the unserved part, unless the employer waived it. Art. 164 only says the contract ends when the worker leaves; sources disagree.",
      "افتراض (ثقة ضعيفة): العامل اللي يمشي من غير ما يكمل مهلة الإخطار ممكن يلتزم لصاحب العمل بأجره عن الجزء الباقي، إلا لو صاحب العمل أعفاه. المادة ١٦٤ بتقول بس إن العقد بينتهي من وقت تركه العمل، والمصادر مختلفة.",
    ),
    Q(
      "notice-partial",
      "check",
      ["156", "164"],
      "Pay for the unserved part of the notice = monthly wage × unserved months.",
      "بدل الجزء الباقي من المهلة = الأجر الشهري × الشهور الباقية.",
    ),
  ].map((q) => [q.id, q]),
);

export const oq = (...ids: string[]): OpenQuestion[] => ids.map((id) => OPEN_QUESTIONS[id]);
