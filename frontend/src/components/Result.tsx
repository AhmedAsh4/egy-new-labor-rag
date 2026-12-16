import { useState } from "react";
import { useI18n } from "../i18n/context";
import { SITUATION_INFO, type FormValues, type Situation } from "../data/situations";
import { ARTICLES_BY_SITUATION } from "../data/placeholder/articles";
import { calculate } from "../lib/calc";
import { formatMoney, formatNumber, formatValue } from "../lib/format";
import { ExampleTag } from "./ExampleTag";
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
  const title = pick(SITUATION_INFO[situation].title);
  const articles = ARTICLES_BY_SITUATION[situation];

  const copy = () => {
    const lines = [
      `${title}: ${formatMoney(lang, r.total)}${r.placeholder ? ` (${t("exampleAmount")})` : ""}`,
      ...r.steps.map((s) => `- ${pick(s.label)}: ${formatValue(lang, s.value, s.unit)}`),
    ];
    navigator.clipboard
      ?.writeText(lines.join("\n"))
      .then(() => {
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
      })
      .catch(() => {});
  };

  return (
    <div className="res">
      <div>
        <h2 tabIndex={-1} className="sr-only">
          {t("stepResult")}
        </h2>
        <div className="amount">
          <div className="lbl">
            {title} · {t("estimated")} <ExampleTag show={r.placeholder} />
          </div>
          <div className="big">{formatMoney(lang, r.total)}</div>
          <div className="sm">
            {r.summary && `${formatValue(lang, r.summary.value, r.summary.unit)} · `}
            {r.placeholder && t("exampleAmount")}
          </div>
        </div>
        {r.warning && (
          <div className="warn" role="note">
            {pick(r.warning)}
          </div>
        )}
        <div className="panel gap-top">
          <h3>{t("howH")}</h3>
          <ol className="work">
            {r.steps.map((s, i) => (
              <li key={i}>
                <span className="n" aria-hidden="true">
                  {formatNumber(lang, i + 1)}
                </span>
                <span>
                  {pick(s.label)}
                  {(s.qty || s.why) && (
                    <span className="why">
                      {s.qty && `${formatValue(lang, s.qty.value, s.qty.unit)} `}
                      {s.why && pick(s.why)}
                    </span>
                  )}
                </span>
                <span className="v">{formatValue(lang, s.value, s.unit)}</span>
              </li>
            ))}
            <li className="tot">
              <span />
              <span>
                <b>{t("total")}</b>
              </span>
              <span className="v">{formatMoney(lang, r.total)}</span>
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
      </div>
      <div>
        <div className="panel">
          <h3>{t("articlesH")}</h3>
          <div className="arts">
            {articles.map((a, i) => (
              <details key={a.number} className="art" open={i === 0}>
                <summary>
                  <span className="num">
                    {t("article")} {formatNumber(lang, Number(a.number))}
                  </span>
                  <span className="t">{pick(a.title)}</span>
                  <ExampleTag show={a.placeholder} />
                  <Chevron />
                </summary>
                <div className="body">
                  {pick(a.text)}
                  <div className="src">{pick(a.source)}</div>
                </div>
              </details>
            ))}
          </div>
        </div>
        <FollowUpChat situation={situation} messages={chat} onMessages={onChat} citation={articles[0]} />
      </div>
    </div>
  );
}
