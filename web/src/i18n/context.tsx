import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { STRINGS, type Bi, type Lang, type StringKey } from "./strings";

interface I18n {
  lang: Lang;
  setLang: (l: Lang) => void;
  t: (k: StringKey) => string;
  pick: (b: Bi) => string;
}

const Ctx = createContext<I18n | null>(null);
const KEY = "lang";

function initialLang(): Lang {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "ar" || saved === "en") return saved;
  } catch {
    /* storage blocked */
  }
  return "ar";
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLang] = useState<Lang>(initialLang);

  useEffect(() => {
    const root = document.documentElement;
    root.lang = lang;
    root.dir = lang === "ar" ? "rtl" : "ltr";
    document.title = STRINGS[lang].app;
    try {
      localStorage.setItem(KEY, lang);
    } catch {
      /* storage blocked */
    }
  }, [lang]);

  const value = useMemo<I18n>(
    () => ({ lang, setLang, t: (k) => STRINGS[lang][k], pick: (b) => b[lang] }),
    [lang],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useI18n(): I18n {
  const v = useContext(Ctx);
  if (!v) throw new Error("useI18n outside I18nProvider");
  return v;
}
