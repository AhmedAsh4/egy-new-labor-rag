import { useI18n } from "../i18n/context";
import { Logo } from "./icons";

export type Tab = "calc" | "compare" | "search" | "stats";

export function Header({ tab }: { tab: Tab }) {
  const { t, lang, setLang } = useI18n();
  return (
    <header className="site-header">
      <div className="wrap">
        <div className="top">
          <div className="logo">
            <Logo />
            <span>{t("app")}</span>
          </div>
          <button
            className="lang"
            type="button"
            lang={lang === "ar" ? "en" : "ar"}
            aria-label={t("langSwitchLabel")}
            onClick={() => setLang(lang === "ar" ? "en" : "ar")}
          >
            {t("langSwitch")}
          </button>
        </div>
        <div className="hero">
          <h1>{t("h1")}</h1>
          <p>{t("lead")}</p>
        </div>
        <nav className="tabs" aria-label={t("app")}>
          <a href="#calc" aria-current={tab === "calc" ? "page" : undefined}>
            {t("tabCalc")}
          </a>
          <a href="#compare" aria-current={tab === "compare" ? "page" : undefined}>
            {t("tabCmp")}
          </a>
          <a href="#search" aria-current={tab === "search" ? "page" : undefined}>
            {t("tabSearch")}
          </a>
          <a href="#stats" aria-current={tab === "stats" ? "page" : undefined}>
            {t("tabStats")}
          </a>
        </nav>
      </div>
    </header>
  );
}
