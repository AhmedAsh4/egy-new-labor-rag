import { useI18n } from "../i18n/context";
import { COMPARISONS, type Segment } from "../data/placeholder/comparisons";
import type { Situation } from "../data/situations";
import type { StringKey } from "../i18n/strings";
import { ExampleTag } from "./ExampleTag";

const TYPE_LABEL: Record<string, StringKey> = { changed: "typeChanged", new: "typeNew", same: "typeSame" };

function ArticleText({ segments }: { segments: Segment[] }) {
  const { t } = useI18n();
  return (
    <p>
      {segments.map((s, i) =>
        s.kind === "del" ? (
          <del key={i} aria-label={`${t("removed")}: ${s.text}`}>
            {s.text}
          </del>
        ) : s.kind === "ins" ? (
          <ins key={i} aria-label={`${t("added")}: ${s.text}`}>
            {s.text}
          </ins>
        ) : (
          <span key={i}>{s.text}</span>
        ),
      )}
    </p>
  );
}

interface Props {
  topic: string;
  onTopic: (id: string) => void;
  onUseCalculator: (s: Situation) => void;
}

export function Compare({ topic, onTopic, onUseCalculator }: Props) {
  const { t, pick, lang } = useI18n();
  const c = COMPARISONS.find((x) => x.id === topic) ?? COMPARISONS[0];

  return (
    <section aria-labelledby="cmp-title">
      <h2 id="cmp-title">{t("cmpH")}</h2>
      <p className="sub">{t("cmpSub")}</p>
      <div className="chips" role="group" aria-label={t("topicsLabel")}>
        {COMPARISONS.map((x) => (
          <button key={x.id} type="button" className="chip" aria-pressed={x.id === c.id} onClick={() => onTopic(x.id)}>
            {pick(x.topic)}
          </button>
        ))}
      </div>
      <div className="cmp">
        <article className="law">
          <div className="hd">
            <div>
              <div className="who">{t("oldLaw")}</div>
              <div className="yr">{t("oldLawNo")}</div>
            </div>
            <div className="an">{c.oldNumber ? `${t("article")} ${c.oldNumber[lang]}` : t("noMatch")}</div>
          </div>
          <ArticleText segments={c.oldText[lang]} />
        </article>
        <article className="law new">
          <div className="hd">
            <div>
              <div className="who">{t("newLaw")}</div>
              <div className="yr">{t("newLawNo")}</div>
            </div>
            <div className="an">
              {t("article")} {c.newNumber[lang]}
            </div>
          </div>
          <ArticleText segments={c.newText[lang]} />
        </article>
      </div>
      <div className="legend">
        <span>
          <del>{t("removed")}</del>
        </span>
        <span>
          <ins>{t("added")}</ins>
        </span>
        <ExampleTag show={c.placeholder} />
      </div>
      <div className="panel gap-top">
        <div className="changes-head">
          <h3>{t("changesH")}</h3>
          <span className="badge">{t(TYPE_LABEL[c.type])}</span>
        </div>
        <ul className="changes">
          {c.changes.map((x, i) => (
            <li key={i}>{pick(x)}</li>
          ))}
        </ul>
        <div className="row">
          <button className="btn pri" type="button" onClick={() => onUseCalculator(c.situation)}>
            {t("useCalc")}
          </button>
        </div>
      </div>
    </section>
  );
}
