import { useState } from "react";
import { useI18n } from "../i18n/context";
import { SITUATION_INFO, type FormValues, type Situation } from "../data/situations";
import { calculate } from "../lib/calc";
import { useLawArticles } from "../lib/articles";
import { formatMoney, formatNumber, formatValue } from "../lib/format";
import type { OpenQuestion } from "../lib/law";
import { Chevron } from "./icons";
import { FollowUpChat, type ChatMessage, type ChatUpdate } from "./FollowUpChat";

interface Props {
  situation: Situation;
  values: FormValues;
  chat: ChatMessage[];
  onChat: ChatUpdate;
  onEdit: () => void;
  onReset: () => void;
}

export function Result({ situation, values, chat, onChat, onEdit, onReset }: Props) {
  const { t, pick, lang } = useI18n();
  const [copied, setCopied] = useState(false);
  const r = calculate(situation, values);
  const texts = useLawArticles();
  const title = pick(SITUATION_INFO[situation].title);
  const total = r.total.toNumber();
  const artNo = (a: string) => (a.startsWith("issuance-") ? `${t("enactment")} ${formatNumber(lang, Number(a.slice(9)))}` : formatNumber(lang, Number(a)));
  const totalText = `${r.isMinimum ? `${t("atLeast")} ` : ""}${formatMoney(lang, total)}`;

  const copy = () => {
    const lines = [
      `${title}: ${totalText} (${t("lawName")})`,
      ...r.parts.flatMap((p) => [
        `${pick(p.title)}:`,
        ...p.result.steps.map((s) => `- ${pick(s.text)}${s.amount ? `: ${formatMoney(lang, s.amount.toNumber())}` : ""}${s.articles.length ? ` [${t("article")} ${s.articles.map(artNo).join("، ")}]` : ""}`),
      ]),
      ...r.assumptions.map((q) => `* ${t("assumption")}: ${pick(q.text)}`),
    ];
    navigator.clipboard
      ?.writeText(lines.join("\n"))
      .then(() => {
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
      })
      .catch(() => {});
  };

  const questionList = (qs: OpenQuestion[]) => (
    <ul className="qs">
      {qs.map((q) => (
        <li key={q.id}>
          {pick(q.text)} <span className="arts-inline">{q.articles.map((a) => `${t("article")} ${artNo(a)}`).join(" · ")}</span>
        </li>
      ))}
    </ul>
  );

  let n = 0;
  return (
    <div className="res">
      <div>
        <h2 tabIndex={-1} className="sr-only">
          {t("stepResult")}
        </h2>
        <div className="amount">
          <div className="lbl">
            {title} · {r.isMinimum ? t("minimumAmount") : t("estimated")}
          </div>
          <div className="big">
            {r.isMinimum && <span className="atleast">{t("atLeast")} </span>}
            {formatMoney(lang, total)}
          </div>
          <div className="sm">
            {r.summary && `${formatValue(lang, r.summary.value, r.summary.unit)} · `}
            {r.service && `${t("serviceLen")}: ${formatNumber(lang, r.service.years)} ${t("years")} ${formatNumber(lang, r.service.months)} ${t("months")} · `}
            {t("lawName")}
          </div>
        </div>
        {r.warnings.map((w, i) => (
          <div key={i} className="warn" role="note">
            {pick(w)}
          </div>
        ))}
        <div className="panel gap-top">
          <h3>{t("howH")}</h3>
          {r.parts.map((p, pi) => (
            <section key={pi} className="part">
              <h4>
                {pick(p.title)}
                {p.result.amount && <span className="v">{formatMoney(lang, p.result.amount.toNumber())}</span>}
              </h4>
              <ol className="work">
                {p.result.steps.map((s, i) => (
                  <li key={i}>
                    <span className="n" aria-hidden="true">
                      {formatNumber(lang, ++n)}
                    </span>
                    <span>
                      {pick(s.text)}
                      {s.articles.length > 0 && (
                        <span className="why">
                          {s.articles.map((a) => (
                            <span key={a} className="achip">
                              {t("article")} {artNo(a)}
                            </span>
                          ))}
                        </span>
                      )}
                    </span>
                    <span className="v">{s.amount ? formatMoney(lang, s.amount.toNumber()) : ""}</span>
                  </li>
                ))}
              </ol>
            </section>
          ))}
          <ol className="work">
            <li className="tot">
              <span />
              <span>
                <b>{t("total")}</b>
              </span>
              <span className="v">{totalText}</span>
            </li>
          </ol>
          <div className="row">
            <button className="btn" type="button" onClick={onEdit}>
              {t("editDetails")}
            </button>
            <button className="btn" type="button" onClick={copy}>
              {copied ? t("copied") : t("copy")}
            </button>
            <button className="btn link" type="button" onClick={onReset}>
              {t("startOver")}
            </button>
          </div>
          <span className="sr-only" aria-live="polite">
            {copied ? t("copied") : ""}
          </span>
        </div>
        {(r.assumptions.length > 0 || r.checks.length > 0 || r.notes.length > 0) && (
          <div className="panel gap-top">
            {r.assumptions.length > 0 && (
              <>
                <h3>{t("assumptionsH")}</h3>
                <p className="small">{t("assumptionsSub")}</p>
                {questionList(r.assumptions)}
              </>
            )}
            {r.checks.length > 0 && (
              <>
                <h3>{t("checksH")}</h3>
                {questionList(r.checks)}
              </>
            )}
            {r.notes.length > 0 && (
              <>
                <h3>{t("notesH")}</h3>
                <ul className="qs">
                  {r.notes.map((x, i) => (
                    <li key={i}>{pick(x)}</li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )}
      </div>
      <div>
        <div className="panel">
          <h3>{t("articlesH")}</h3>
          <div className="arts">
            {r.articles.map((a, i) => {
              const doc = texts.get(a);
              return (
                <details key={a} className="art" open={i === 0}>
                  <summary>
                    <span className="num">
                      {t("article")} {artNo(a)}
                    </span>
                    <span className="t">{doc?.sections.at(-1) ?? ""}</span>
                    <Chevron />
                  </summary>
                  <div className="body" dir="rtl" lang="ar">
                    {doc ? doc.text : t("searchLoading")}
                    <div className="src">{t("lawName")}</div>
                  </div>
                </details>
              );
            })}
          </div>
        </div>
        <FollowUpChat situation={situation} messages={chat} onMessages={onChat} citation={r.articles[0]} />
      </div>
    </div>
  );
}
