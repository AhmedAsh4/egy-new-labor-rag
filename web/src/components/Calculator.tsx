import { useEffect, useRef } from "react";
import { useI18n } from "../i18n/context";
import { SITUATIONS, SITUATION_INFO, type Field, type FormValues, type Situation } from "../data/situations";
import { formatNumber } from "../lib/format";
import { SituationIcon } from "./icons";
import { Result } from "./Result";
import type { ChatMessage, ChatUpdate } from "./FollowUpChat";

export type Step = 1 | 2 | 3;

interface Props {
  step: Step;
  situation: Situation;
  values: FormValues;
  chat: ChatMessage[];
  onPick: (s: Situation) => void;
  onChange: (id: string, value: string) => void;
  onStep: (s: Step) => void;
  onReset: () => void;
  onChat: ChatUpdate;
}

export function Calculator(p: Props) {
  const { t, lang } = useI18n();
  const stageRef = useRef<HTMLDivElement>(null);
  // Starts at 1 so arriving on a later step (e.g. from the compare tab) also moves focus.
  const prevStep = useRef<Step>(1);

  // Move focus to the new step's heading so keyboard and screen-reader users follow along.
  useEffect(() => {
    if (prevStep.current === p.step) return;
    prevStep.current = p.step;
    stageRef.current?.querySelector<HTMLElement>("h2")?.focus({ preventScroll: true });
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    stageRef.current?.scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" });
  }, [p.step]);

  const labels = [t("stepSituation"), t("stepDetails"), t("stepResult")];
  return (
    <section aria-labelledby="calc-title">
      <h2 id="calc-title" className="sr-only">
        {t("tabCalc")}
      </h2>
      <ol className="steps">
        {labels.map((l, i) => {
          const n = i + 1;
          const state = n === p.step ? "on" : n < p.step ? "done" : "";
          return (
            <li key={n} className={state} aria-current={n === p.step ? "step" : undefined}>
              <b aria-hidden="true">{n < p.step ? "✓" : formatNumber(lang, n)}</b>
              {l}
            </li>
          );
        })}
      </ol>
      <div ref={stageRef} className="stage">
        {p.step === 1 && <Picker selected={p.situation} onPick={p.onPick} />}
        {p.step === 2 && (
          <DetailsForm situation={p.situation} values={p.values} onChange={p.onChange} onBack={() => p.onStep(1)} onSubmit={() => p.onStep(3)} />
        )}
        {p.step === 3 && (
          <Result
            situation={p.situation}
            values={p.values}
            chat={p.chat}
            onChat={p.onChat}
            onEdit={() => p.onStep(2)}
            onReset={p.onReset}
          />
        )}
      </div>
    </section>
  );
}

function Picker({ selected, onPick }: { selected: Situation; onPick: (s: Situation) => void }) {
  const { t, pick } = useI18n();
  return (
    <>
      <h2 tabIndex={-1}>{t("pickH")}</h2>
      <p className="sub">{t("pickSub")}</p>
      <div className="sits">
        {SITUATIONS.map((s) => (
          <button key={s} type="button" className={`sit${s === selected ? " last" : ""}`} onClick={() => onPick(s)}>
            <span className="ic">
              <SituationIcon situation={s} />
            </span>
            <strong>{pick(SITUATION_INFO[s].title)}</strong>
            <span>{pick(SITUATION_INFO[s].description)}</span>
          </button>
        ))}
      </div>
    </>
  );
}

function DetailsForm(p: {
  situation: Situation;
  values: FormValues;
  onChange: (id: string, value: string) => void;
  onBack: () => void;
  onSubmit: () => void;
}) {
  const { t, pick } = useI18n();
  const info = SITUATION_INFO[p.situation];
  return (
    <div className="panel">
      <div className="form-head">
        <span className="ic solid">
          <SituationIcon situation={p.situation} />
        </span>
        <div>
          <h2 tabIndex={-1}>{pick(info.title)}</h2>
          <p className="sub flush">{t("formSub")}</p>
        </div>
      </div>
      <form
        className="grid"
        onSubmit={(e) => {
          e.preventDefault();
          p.onSubmit();
        }}
      >
        {info.fields.map((f) => (
          <FieldInput key={f.id} field={f} id={`f-${p.situation}-${f.id}`} value={p.values[f.id] ?? ""} onChange={(v) => p.onChange(f.id, v)} />
        ))}
        <div className="row span-all">
          <button className="btn pri" type="submit">
            {t("calculate")}
          </button>
          <button className="btn" type="button" onClick={p.onBack}>
            {t("back")}
          </button>
        </div>
      </form>
    </div>
  );
}

function FieldInput({ field, id, value, onChange }: { field: Field; id: string; value: string; onChange: (v: string) => void }) {
  const { pick } = useI18n();
  const hintId = field.hint ? `${id}-hint` : undefined;
  return (
    <label htmlFor={id}>
      <span>
        {pick(field.label)}
        {field.hint && (
          <small id={hintId}> {pick(field.hint)}</small>
        )}
      </span>
      {field.type === "select" ? (
        <select id={id} value={value} onChange={(e) => onChange(e.target.value)} aria-describedby={hintId}>
          {field.options?.map((o) => (
            <option key={o.value} value={o.value}>
              {pick(o.label)}
            </option>
          ))}
        </select>
      ) : (
        <input
          id={id}
          type={field.type}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          aria-describedby={hintId}
          {...(field.type === "number" ? { inputMode: "decimal" as const, min: 0, step: "any" } : {})}
        />
      )}
    </label>
  );
}
