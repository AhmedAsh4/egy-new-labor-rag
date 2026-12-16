import type { Bi, Lang } from "../../i18n/strings";
import type { Situation } from "../situations";

/** A run of article text: unchanged, removed in the new law, or added in it. */
export type Segment = { kind: "same" | "del" | "ins"; text: string };

export type ChangeType = "changed" | "new" | "same";

export interface Comparison {
  id: string;
  topic: Bi;
  type: ChangeType;
  /** Calculator that matches this topic. */
  situation: Situation;
  /** Article number in Law 12/2003, or null when there is no matching article. */
  oldNumber: Record<Lang, string> | null;
  newNumber: Record<Lang, string>;
  oldText: Record<Lang, Segment[]>;
  newText: Record<Lang, Segment[]>;
  changes: Bi[];
  placeholder: boolean;
}

const s = (text: string): Segment => ({ kind: "same", text });
const del = (text: string): Segment => ({ kind: "del", text });
const ins = (text: string): Segment => ({ kind: "ins", text });

/**
 * PLACEHOLDER comparison pairs. Article numbers, texts and change summaries are
 * examples for the UI only; the real old/new article mapping is not built yet.
 */
export const COMPARISONS: Comparison[] = [
  {
    id: "leave",
    topic: { ar: "الإجازة السنوية", en: "Annual leave" },
    type: "changed",
    situation: "leave",
    oldNumber: { ar: "٤٧", en: "47" },
    newNumber: { ar: "٤٧", en: "47" },
    oldText: {
      ar: [s("نص مثال: يستحق العامل إجازة سنوية بعد قضاء مدة "), del("سنة كاملة"), s(" في الخدمة، ويحدد صاحب العمل مواعيدها.")],
      en: [s("Example text: A worker is entitled to annual leave after serving "), del("one full year"), s(", on dates the employer sets.")],
    },
    newText: {
      ar: [s("نص مثال: يستحق العامل إجازة سنوية بعد قضاء مدة "), ins("ستة أشهر"), s(" في الخدمة، ويحدد صاحب العمل مواعيدها "), ins("بالاتفاق مع العامل"), s(".")],
      en: [s("Example text: A worker is entitled to annual leave after serving "), ins("six months"), s(", on dates the employer sets "), ins("in agreement with the worker"), s(".")],
    },
    changes: [
      { ar: "مدة الاستحقاق بقت أقصر (مثال)", en: "Shorter qualifying period (example)" },
      { ar: "ميعاد الإجازة بقى بالاتفاق (مثال)", en: "Leave dates now agreed (example)" },
    ],
    placeholder: true,
  },
  {
    id: "notice",
    topic: { ar: "مهلة الإخطار", en: "Notice period" },
    type: "changed",
    situation: "fired",
    oldNumber: { ar: "١١١", en: "111" },
    newNumber: { ar: "١٤٦", en: "146" },
    oldText: {
      ar: [s("نص مثال: على الطرف الذي ينهي العقد أن يخطر الطرف الآخر كتابة قبل الإنهاء "), del("بشهرين"), s(".")],
      en: [s("Example text: The party ending the contract must notify the other in writing "), del("two months"), s(" before.")],
    },
    newText: {
      ar: [s("نص مثال: على الطرف الذي ينهي العقد أن يخطر الطرف الآخر كتابة قبل الإنهاء "), ins("بثلاثة أشهر إذا زادت مدة الخدمة على عشر سنوات"), s(".")],
      en: [s("Example text: The party ending the contract must notify the other in writing "), ins("three months before where service exceeds ten years"), s(".")],
    },
    changes: [
      { ar: "المهلة بقت مرتبطة بمدة الخدمة (مثال)", en: "Notice now tied to length of service (example)" },
      { ar: "رقم المادة اتغير من ١١١ لـ ١٤٦ (مثال)", en: "Article renumbered from 111 to 146 (example)" },
    ],
    placeholder: true,
  },
  {
    id: "overtime",
    topic: { ar: "الساعات الإضافية", en: "Overtime" },
    type: "changed",
    situation: "overtime",
    oldNumber: { ar: "٨٥", en: "85" },
    newNumber: { ar: "٨٠", en: "80" },
    oldText: {
      ar: [s("نص مثال: يستحق العامل عن ساعات العمل الإضافية أجرًا يوازي أجره "), del("مضافًا إليه نسبة"), s(" عن ساعات النهار.")],
      en: [s("Example text: Overtime is paid at the worker's wage "), del("plus a percentage"), s(" for daytime hours.")],
    },
    newText: {
      ar: [s("نص مثال: يستحق العامل عن ساعات العمل الإضافية أجرًا يوازي أجره "), ins("مضافًا إليه نسبة أعلى"), s(" عن ساعات النهار "), ins("ونسبة مستقلة عن ساعات الليل"), s(".")],
      en: [s("Example text: Overtime is paid at the worker's wage "), ins("plus a higher percentage"), s(" for daytime hours "), ins("and a separate rate for night hours"), s(".")],
    },
    changes: [
      { ar: "نسبة منفصلة لساعات الليل (مثال)", en: "Separate night rate (example)" },
      { ar: "حد أقصى جديد للساعات (مثال)", en: "New cap on hours (example)" },
    ],
    placeholder: true,
  },
  {
    id: "resign",
    topic: { ar: "الاستقالة", en: "Resignation" },
    type: "new",
    situation: "resigned",
    oldNumber: null,
    newNumber: { ar: "١٢٧", en: "127" },
    oldText: {
      ar: [s("لا توجد مادة مقابلة في القانون القديم (مثال).")],
      en: [s("No matching article in the old law (example).")],
    },
    newText: {
      ar: [s("نص مثال: "), ins("لا يعتد باستقالة العامل إلا إذا كانت مكتوبة وموثقة لدى الجهة المختصة"), s(".")],
      en: [s("Example text: "), ins("A resignation counts only if written and registered with the competent office"), s(".")],
    },
    changes: [{ ar: "مادة جديدة تحمي العامل من الاستقالة المسبقة (مثال)", en: "New article protecting against pre-signed resignations (example)" }],
    placeholder: true,
  },
  {
    id: "wages",
    topic: { ar: "صرف الأجر", en: "Paying wages" },
    type: "same",
    situation: "resigned",
    oldNumber: { ar: "٣٨", en: "38" },
    newNumber: { ar: "٤٨", en: "48" },
    oldText: {
      ar: [s("نص مثال: تؤدى الأجور في أحد أيام العمل وفي مكانه بالعملة المتداولة.")],
      en: [s("Example text: Wages are paid on a working day, at the workplace, in the legal currency.")],
    },
    newText: {
      ar: [s("نص مثال: تؤدى الأجور في أحد أيام العمل وفي مكانه بالعملة المتداولة.")],
      en: [s("Example text: Wages are paid on a working day, at the workplace, in the legal currency.")],
    },
    changes: [{ ar: "النص زي ما هو، رقم المادة بس اتغير (مثال)", en: "Same text, new article number (example)" }],
    placeholder: true,
  },
];
