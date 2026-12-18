import { STRINGS, type Lang } from "../i18n/strings";
import type { Unit } from "./calc";

export function formatNumber(lang: Lang, n: number, maxDigits = 0): string {
  return new Intl.NumberFormat(lang === "ar" ? "ar-EG" : "en-US", { maximumFractionDigits: maxDigits }).format(n);
}

/** EGP with up to two decimals (piastres), as the calculators round. */
export function formatMoney(lang: Lang, n: number): string {
  return `${formatNumber(lang, n, 2)} ${STRINGS[lang].egp}`;
}

export function formatValue(lang: Lang, n: number, unit: Unit): string {
  if (unit === "egp") return formatMoney(lang, n);
  return `${formatNumber(lang, n, unit === "years" ? 1 : 0)} ${STRINGS[lang][unit]}`;
}
