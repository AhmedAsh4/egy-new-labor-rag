import { useI18n } from "../i18n/context";

/** Marks content that comes from placeholder data. */
export function ExampleTag({ show = true, className = "" }: { show?: boolean; className?: string }) {
  const { t } = useI18n();
  if (!show) return null;
  return <span className={`tag ${className}`.trim()}>{t("example")}</span>;
}
