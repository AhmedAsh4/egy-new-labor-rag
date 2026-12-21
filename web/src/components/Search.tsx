import { useEffect, useRef, useState } from "react";
import { useI18n } from "../i18n/context";
import type { StringKey } from "../i18n/strings";
import { formatNumber } from "../lib/format";
import { loadSearchIndex, type SearchHit } from "../lib/search";
import { hybridSearch, loadDenseIndex, loadQueryEmbedder, type DenseIndex, type QueryEmbedder } from "../lib/hybrid";
import { remoteSearch, serverHybridAvailable } from "../lib/remoteSearch";

type LawFilter = "14/2025" | "12/2003" | "both";
const FILTERS: [LawFilter, StringKey][] = [
  ["14/2025", "newLaw"],
  ["12/2003", "oldLaw"],
  ["both", "searchBoth"],
];
const MAX_RESULTS = 8;
const SNIPPET = 260;

type State = { kind: "idle" } | { kind: "loading" } | { kind: "error" } | { kind: "done"; query: string; hits: SearchHit[]; hybrid: boolean };
/** Meaning search: off, on the server, downloading the query model (0-1), ready in the browser, or failed (keyword search only). */
type Model = { kind: "off" } | { kind: "server" } | { kind: "loading"; progress: number } | { kind: "ready"; embed: QueryEmbedder } | { kind: "failed" };

/**
 * Search over both laws in the browser (static index, no server needed).
 * Keyword (BM25) by default. Meaning search fuses BM25 with dense ranks: on the
 * retrieval service when one is configured and running hybrid
 * (lib/remoteSearch.ts), else in the browser with the published article
 * vectors (lib/hybrid.ts). A failed server search falls back to browser BM25.
 */
export function Search() {
  const { t, lang } = useI18n();
  const [query, setQuery] = useState("");
  const [law, setLaw] = useState<LawFilter>("14/2025");
  const [state, setState] = useState<State>({ kind: "idle" });
  const [dense, setDense] = useState<DenseIndex | null>(null);
  const [model, setModel] = useState<Model>({ kind: "off" });
  const [server, setServer] = useState(false);
  const modelRef = useRef(model);
  modelRef.current = model;

  useEffect(() => {
    let live = true;
    loadSearchIndex()
      .then((idx) => loadDenseIndex(idx.fingerprint))
      .then((d) => live && setDense(d))
      .catch(() => {});
    void serverHybridAvailable().then((ok) => live && setServer(ok));
    return () => {
      live = false;
    };
  }, []);

  const run = async (q: string, filter: LawFilter, m: Model = modelRef.current) => {
    if (!q.trim()) return;
    setState({ kind: "loading" });
    try {
      const index = await loadSearchIndex();
      const lawFilter = filter === "both" ? null : filter;
      if (m.kind === "server") {
        try {
          const r = await remoteSearch(index, q, MAX_RESULTS, lawFilter);
          setState({ kind: "done", query: q, hits: r.hits, hybrid: r.mode === "hybrid" });
          return;
        } catch {
          // fall through to keyword search in the browser for this query
        }
      }
      let vector: Float32Array | null = null;
      if (m.kind === "ready" && dense) vector = await m.embed(q).catch(() => null);
      const hits = hybridSearch(index, dense, q, vector, MAX_RESULTS, lawFilter);
      setState({ kind: "done", query: q, hits, hybrid: vector !== null });
    } catch {
      setState({ kind: "error" });
    }
  };

  const toggleMeaning = async () => {
    if (model.kind === "ready" || model.kind === "loading" || model.kind === "server") {
      setModel({ kind: "off" });
      if (state.kind === "done") void run(state.query, law, { kind: "off" });
      return;
    }
    if (server || (await serverHybridAvailable())) {
      const next: Model = { kind: "server" };
      setModel(next);
      if (state.kind === "done") void run(state.query, law, next);
      return;
    }
    if (!dense) return;
    setModel({ kind: "loading", progress: 0 });
    try {
      const embed = await loadQueryEmbedder(dense, (progress) => setModel((cur) => (cur.kind === "loading" ? { kind: "loading", progress } : cur)));
      let next: Model = { kind: "ready", embed };
      setModel((cur) => {
        if (cur.kind === "off") next = cur; // switched off while downloading
        return next;
      });
      if (next.kind === "ready" && state.kind === "done") void run(state.query, law, next);
    } catch {
      setModel({ kind: "failed" });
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
      {(dense || server) && (
        <div className="meaning">
          <label>
            <input type="checkbox" checked={model.kind === "ready" || model.kind === "loading" || model.kind === "server"} onChange={() => void toggleMeaning()} />
            <span>{t("hybridToggle")}</span>
          </label>
          <p className="sub flush small" aria-live="polite">
            {model.kind === "loading"
              ? `${t("hybridLoading")} ${formatNumber(lang, Math.round(model.progress * 100))}%`
              : model.kind === "failed"
                ? t("hybridFailed")
                : t(server ? "hybridServerHint" : "hybridHint")}
          </p>
        </div>
      )}

      <div aria-live="polite">
        {state.kind === "loading" && <p className="sub">{t("searchLoading")}</p>}
        {state.kind === "error" && <p className="sub">{t("searchError")}</p>}
        {state.kind === "done" && state.hits.length === 0 && <p className="sub">{t("searchEmpty")}</p>}
        {state.kind === "done" && state.hits.length > 0 && (dense || server) && (
          <p className="sub flush small">{t(state.hybrid ? "modeHybrid" : "modeKeyword")}</p>
        )}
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
