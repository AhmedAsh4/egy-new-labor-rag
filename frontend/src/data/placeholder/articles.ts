import type { Bi } from "../../i18n/strings";
import type { Situation } from "../situations";

export interface ArticleRef {
  /** Article number in Law 14/2025. PLACEHOLDER until the mapping is built. */
  number: string;
  title: Bi;
  /** Original Arabic text. PLACEHOLDER until extracted from the official source. */
  text: Bi;
  source: Bi;
  placeholder: boolean;
}

const PLACEHOLDER_TEXT: Bi = {
  ar: "هنا هيظهر نص المادة الأصلي بالعربي كما ورد في القانون، مع رقم الصفحة ورابط المصدر الرسمي. النص ده مكان فاضي للعرض.",
  en: "The original Arabic article text will show here as published, with its page number and a link to the official source. This text is a placeholder.",
};
const PLACEHOLDER_SOURCE: Bi = {
  ar: "قانون العمل رقم ١٤ لسنة ٢٠٢٥ · المصدر: الجريدة الرسمية (رابط يظهر هنا)",
  en: "Labour Law No. 14 of 2025 · Source: Official Gazette (link shows here)",
};

const a = (number: string, ar: string, en: string): ArticleRef => ({
  number,
  title: { ar, en },
  text: PLACEHOLDER_TEXT,
  source: PLACEHOLDER_SOURCE,
  placeholder: true,
});

/** PLACEHOLDER: article numbers and titles are examples, not a reviewed mapping. */
export const ARTICLES_BY_SITUATION: Record<Situation, ArticleRef[]> = {
  fired: [
    a("123", "إنهاء عقد العمل غير محدد المدة", "Ending an open-ended contract"),
    a("145", "التعويض عن الإنهاء بدون مبرر", "Compensation for unjustified dismissal"),
    a("146", "مهلة الإخطار", "Notice period"),
  ],
  resigned: [
    a("127", "استقالة العامل", "Resignation by the worker"),
    a("146", "مهلة الإخطار", "Notice period"),
    a("48", "صرف الأجر المستحق", "Payment of wages due"),
  ],
  leave: [
    a("47", "الإجازة السنوية", "Annual leave"),
    a("49", "تأجيل الإجازة وصرف مقابلها", "Deferring leave and cash in lieu"),
  ],
  overtime: [
    a("80", "ساعات العمل الإضافية", "Overtime hours"),
    a("82", "العمل في أيام الراحة", "Work on rest days"),
  ],
};
