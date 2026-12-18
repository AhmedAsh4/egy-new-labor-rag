import type { Bi } from "../i18n/strings";

export const SITUATIONS = ["fired", "resigned", "leave", "overtime"] as const;
export type Situation = (typeof SITUATIONS)[number];

export function isSituation(v: unknown): v is Situation {
  return typeof v === "string" && (SITUATIONS as readonly string[]).includes(v);
}

export type FieldType = "number" | "date" | "select";

export interface Field {
  id: string;
  type: FieldType;
  label: Bi;
  hint?: Bi;
  /** Pre-filled value so the flow can be tried quickly. */
  defaultValue: string;
  options?: { value: string; label: Bi }[];
}

export interface SituationInfo {
  title: Bi;
  description: Bi;
  fields: Field[];
  /** Suggested follow-up questions shown as chips under the result. */
  suggestions: Bi[];
}

const wage: Field = {
  id: "wage",
  type: "number",
  label: { ar: "الأجر الشهري", en: "Monthly wage" },
  hint: { ar: "بالجنيه، قبل الخصومات", en: "EGP, before deductions" },
  defaultValue: "9000",
};
const start = (d: string): Field => ({
  id: "start",
  type: "date",
  label: { ar: "تاريخ بداية الشغل", en: "Start date" },
  defaultValue: d,
});
const end: Field = {
  id: "end",
  type: "date",
  label: { ar: "آخر يوم شغل", en: "Last working day" },
  defaultValue: "2026-11-30",
};
const leaveLeft = (d: string): Field => ({
  id: "leaveLeft",
  type: "number",
  label: { ar: "أيام إجازة متبقية", en: "Unused leave days" },
  defaultValue: d,
});
const yesNo = [
  { value: "yes", label: { ar: "أيوه", en: "Yes" } },
  { value: "no", label: { ar: "لأ", en: "No" } },
];
const thisMonth: Bi = { ar: "في الشهر ده", en: "This month" };

export const SITUATION_INFO: Record<Situation, SituationInfo> = {
  fired: {
    title: { ar: "اترفدت", en: "I was fired" },
    description: { ar: "صاحب العمل أنهى عقدك", en: "Your employer ended the contract" },
    fields: [
      wage,
      start("2019-03-01"),
      end,
      {
        id: "reason",
        type: "select",
        label: { ar: "سبب الرفد", en: "Reason given" },
        defaultValue: "none",
        options: [
          { value: "none", label: { ar: "من غير سبب واضح", en: "No clear reason" } },
          { value: "econ", label: { ar: "ظروف اقتصادية", en: "Economic reasons" } },
          { value: "misconduct", label: { ar: "اتهام بخطأ جسيم", en: "Alleged serious misconduct" } },
          { value: "fixed", label: { ar: "إنهاء عقد محدد المدة قبل ميعاده", en: "Employer ended a fixed-term contract" } },
        ],
      },
      {
        id: "notice",
        type: "select",
        label: { ar: "اتبلغت بالرفد قبلها بفترة؟", en: "Were you given notice?" },
        defaultValue: "no",
        options: [yesNo[1], yesNo[0]],
      },
      leaveLeft("7"),
    ],
    suggestions: [
      { ar: "لو مضيت على استقالة أول يوم شغل؟", en: "What if I signed a resignation on day one?" },
      { ar: "أقدّم شكوى فين وفي خلال قد إيه؟", en: "Where do I file a complaint, and by when?" },
      { ar: "يقدر يخصم حاجة من المبلغ ده؟", en: "Can they deduct from this amount?" },
    ],
  },
  resigned: {
    title: { ar: "استقلت", en: "I resigned" },
    description: { ar: "سبت الشغل بنفسك", en: "You left the job yourself" },
    fields: [
      wage,
      start("2021-06-15"),
      end,
      {
        id: "noticeGiven",
        type: "select",
        label: { ar: "قدمت إخطار كتابي قبل ما تمشي؟", en: "Did you give written notice?" },
        defaultValue: "yes",
        options: yesNo,
      },
      {
        id: "unpaidDays",
        type: "number",
        label: { ar: "أيام شغل ما اتقبضتش", en: "Days worked but not paid" },
        defaultValue: "12",
      },
      leaveLeft("8"),
    ],
    suggestions: [
      { ar: "لازم أكمل فترة الإخطار؟", en: "Do I have to work my notice period?" },
      { ar: "ليا مكافأة نهاية خدمة لو استقلت؟", en: "Do I get end-of-service pay if I resign?" },
      { ar: "إزاي آخد شهادة خبرة؟", en: "How do I get an experience letter?" },
    ],
  },
  leave: {
    title: { ar: "إجازتي السنوية", en: "Annual leave" },
    description: { ar: "كام يوم ليك وقيمتهم", en: "How many days and what they're worth" },
    fields: [
      wage,
      start("2014-02-01"),
      {
        id: "used",
        type: "number",
        label: { ar: "أيام إجازة خدتها السنة دي", en: "Leave days taken this year" },
        defaultValue: "6",
      },
      {
        id: "age",
        type: "number",
        label: { ar: "سنك", en: "Your age" },
        hint: { ar: "فوق ٥٠ سنة الإجازة بتبقى ٣٠ يوم", en: "Over 50, leave rises to 30 days" },
        defaultValue: "35",
      },
    ],
    suggestions: [
      { ar: "ينفع أصرف الإجازة فلوس؟", en: "Can I cash out unused leave?" },
      { ar: "يقدر يرفض ميعاد إجازتي؟", en: "Can they refuse my leave dates?" },
      { ar: "الإجازة بتترحّل للسنة الجاية؟", en: "Does leave carry over to next year?" },
    ],
  },
  overtime: {
    title: { ar: "ساعات إضافية", en: "Overtime" },
    description: { ar: "اشتغلت أكتر من مواعيدك", en: "You worked past your hours" },
    fields: [
      wage,
      { id: "dayHours", type: "number", label: { ar: "ساعات إضافية بالنهار", en: "Daytime overtime hours" }, hint: thisMonth, defaultValue: "10" },
      { id: "nightHours", type: "number", label: { ar: "ساعات إضافية بالليل", en: "Night overtime hours" }, hint: thisMonth, defaultValue: "4" },
      { id: "restDays", type: "number", label: { ar: "أيام اشتغلتها في يوم الراحة الأسبوعية", en: "Weekly rest days worked" }, hint: thisMonth, defaultValue: "1" },
      { id: "holidayDays", type: "number", label: { ar: "أيام اشتغلتها في عيد أو عطلة رسمية", en: "Public holidays worked" }, hint: thisMonth, defaultValue: "0" },
    ],
    suggestions: [
      { ar: "يقدر يجبرني على ساعات إضافية؟", en: "Can they force me to work overtime?" },
      { ar: "ساعات الجمعة بتتحسب إزاي؟", en: "How are Friday hours counted?" },
      { ar: "أعمل إيه لو ما اتدفعتش؟", en: "What if overtime isn't paid?" },
    ],
  },
};

export type FormValues = Record<string, string>;

export function defaultValues(s: Situation): FormValues {
  return Object.fromEntries(SITUATION_INFO[s].fields.map((f) => [f.id, f.defaultValue]));
}
