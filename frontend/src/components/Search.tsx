import { useState } from "react";
import { useI18n } from "../i18n/context";
import type { StringKey } from "../i18n/strings";
import { loadSearchIndex, search, type SearchHit } from "../lib/search";

type LawFilter = "14/2025" | "12/2003" | "both";
const FILTERS: [LawFilter, StringKey][] = [
  ["14/2025", "newLaw"],
  ["12/2003", "oldLaw"],
  ["both", "searchBoth"],
];
const MAX_RESULTS = 8;
const SNIPPET = 260;

type State = { kind: "idle" } | { kind: "loading" } | { kind: "error" } | { kind: "done"; query: string; hits: SearchHit[] };

/** Keyword search over both laws, entirely in the browser (static index, no server). */
export function Search() {
  const { t, lang } = useI18n();
  const [query, setQuery] = useState("");
  const [law, setLaw] = useState<LawFilter>("14/2025");
  const [state, setState] = useState<State>({ kind: "idle" });

  const run = async (q: string, filter: LawFilter) => {
    if (!q.trim()) return;
    setState({ kind: "loading" });
    try {
      const index = await loadSearchIndex();
      setState({ kind: "done", query: q, hits: search(index, q, MAX_RESULTS, filter === "both" ? null : filter) });
    } catch {
      setState({ kind: "error" });
    }
  };

  return (
    <section aria-labelledby="search-title">
      <h2 id="search-title">{t("searchH")}</h2>
      <p className="sub">{t("searchSub")}</p>
      <form
        className="ask"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          void run(query, law);
        }}
      >
        <input
          type="search"
          dir="auto"
          aria-label={t("searchLabel")}
          placeholder={t("searchPlaceholder")}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <button className="btn pri" type="submit" disabled={!query.trim() || state.kind === "loading"}>
          {t("searchGo")}
        </button>
      </form>
      <div className="chips" role="group" aria-label={t("searchLawLabel")}>
        {FILTERS.map(([id, label]) => (
          <button
            key={id}
            type="button"
            className="chip"
            aria-pressed={law === id}
            onClick={() => {
              setLaw(id);
              if (state.kind === "done") void run(state.query, id);
            }}
          >
            {t(label)}
          </button>
        ))}
      </div>
      <p className="sub flush small">{t("searchHow")}</p>

      <div aria-live="polite">
        {state.kind === "loading" && <p className="sub">{t("searchLoading")}</p>}
        {state.kind === "error" && <p className="sub">{t("searchError")}</p>}
        {state.kind === "done" && state.hits.length === 0 && <p className="sub">{t("searchEmpty")}</p>}
        {state.kind === "done" && state.hits.length > 0 && (
          <ol className="results">
            {state.hits.map(({ doc }) => (
              <li key={doc.id} className="law">
                <div className="hd">
                  <div>
                    <div className="who">{lang === "ar" ? doc.label_ar : doc.label_en}</div>
                    <div className="yr">{t(doc.law === "14/2025" ? "newLaw" : "oldLaw")}</div>
                  </div>
                </div>
                {doc.sections.length > 0 && (
                  <div className="yr" lang="ar" dir="rtl">
                    {doc.sections.join(" · ")}
                  </div>
                )}
                {doc.text.length > SNIPPET ? (
                  <details lang="ar" dir="rtl">
                    <summary>{doc.text.slice(0, SNIPPET).trimEnd()}…</summary>
                    <p className="full">{doc.text}</p>
                  </details>
                ) : (
                  <p lang="ar" dir="rtl" className="full">
                    {doc.text}
                  </p>
                )}
              </li>
            ))}
          </ol>
        )}
      </div>
    </section>
  );
}
