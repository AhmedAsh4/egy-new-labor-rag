import { useEffect, useState } from "react";
import { useI18n } from "../i18n/context";
import { formatNumber } from "../lib/format";
import { fetchStats, statsConfigured, type Stats as StatsData, type Window } from "../lib/stats";

/** /stats: how the demo is used, from the API's own telemetry in Cosmos DB. */
export function Stats() {
  const { t, lang } = useI18n();
  const [data, setData] = useState<StatsData | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    if (!statsConfigured) return;
    let live = true;
    fetchStats()
      .then((d) => live && setData(d))
      .catch(() => live && setError(true));
    return () => {
      live = false;
    };
  }, []);

  const n = (v: number | null) => (v === null ? "–" : formatNumber(lang, v));
  const rows = (w: Window): [string, string][] => [
    [t("statsQuestions"), n(w.questions)],
    [t("statsAnswered"), n(w.answered)],
    [t("statsAbstained"), n(w.abstained)],
    [t("statsBusy"), n(w.busy)],
    [t("statsLimited"), n(w.rate_limited)],
    [t("statsSearches"), n(w.searches)],
    [t("statsP50"), w.latency_ms_p50 === null ? "–" : `${n(w.latency_ms_p50)} ms`],
    [t("statsP95"), w.latency_ms_p95 === null ? "–" : `${n(w.latency_ms_p95)} ms`],
  ];

  return (
    <section aria-labelledby="stats-h">
      <h2 id="stats-h">{t("statsH")}</h2>
      <p className="sub">{t("statsSub")}</p>
      {!statsConfigured ? (
        <p>{t("statsOff")}</p>
      ) : error ? (
        <p role="alert">{t("statsError")}</p>
      ) : !data ? (
        <p aria-live="polite">{t("statsLoading")}</p>
      ) : (
        <div className="stats-grid">
          {(
            [
              [t("stats24h"), data.last_24h],
              [t("stats7d"), data.last_7d],
            ] as [string, Window][]
          ).map(([title, w]) => (
            <div key={title} className="stats">
              <h3>{title}</h3>
              <table>
                <tbody>
                  {rows(w).map(([k, v]) => (
                    <tr key={k}>
                      <th scope="row">{k}</th>
                      <td>{v}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
