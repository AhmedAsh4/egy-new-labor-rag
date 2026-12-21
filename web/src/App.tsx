import { useCallback, useEffect, useState } from "react";
import { useI18n } from "./i18n/context";
import { Header, type Tab } from "./components/Header";
import { Calculator, type Step } from "./components/Calculator";
import { Compare } from "./components/Compare";
import { Search } from "./components/Search";
import { Stats } from "./components/Stats";
import type { ChatMessage } from "./components/FollowUpChat";
import { InfoIcon } from "./components/icons";
import { defaultValues, type FormValues, type Situation } from "./data/situations";
import { COMPARISONS } from "./data/placeholder/comparisons";

const tabFromHash = (): Tab =>
  location.hash === "#compare"
    ? "compare"
    : location.hash === "#search"
      ? "search"
      : location.hash === "#stats" || location.pathname === "/stats"
        ? "stats"
        : "calc";

export default function App() {
  const { t } = useI18n();
  const [tab, setTab] = useState<Tab>(tabFromHash);
  const [step, setStep] = useState<Step>(1);
  const [situation, setSituation] = useState<Situation>("fired");
  const [values, setValues] = useState<Partial<Record<Situation, FormValues>>>({});
  const [chats, setChats] = useState<Partial<Record<Situation, ChatMessage[]>>>({});
  const [topic, setTopic] = useState(COMPARISONS[0].id);

  useEffect(() => {
    const onHash = () => setTab(tabFromHash());
    addEventListener("hashchange", onHash);
    return () => removeEventListener("hashchange", onHash);
  }, []);

  const current = values[situation] ?? defaultValues(situation);

  const openSituation = (s: Situation) => {
    setSituation(s);
    setStep(2);
  };

  const onChat = useCallback(
    (fn: (prev: ChatMessage[]) => ChatMessage[]) => setChats((c) => ({ ...c, [situation]: fn(c[situation] ?? []) })),
    [situation],
  );

  return (
    <>
      <a className="skip" href="#main">
        {t("skip")}
      </a>
      <Header tab={tab} />
      <main id="main" className="wrap">
        <div className="note demo" role="note">
          <InfoIcon />
          <strong>{t("demoNote")}</strong>
        </div>
        {tab === "compare" && (
          <div className="note" role="note">
            <InfoIcon />
            <span>{t("placeholderNote")}</span>
          </div>
        )}
        <div className="view">
          {tab === "stats" ? (
            <Stats />
          ) : tab === "search" ? (
            <Search />
          ) : tab === "calc" ? (
            <Calculator
              step={step}
              situation={situation}
              values={current}
              chat={chats[situation] ?? []}
              onPick={openSituation}
              onChange={(id, v) => setValues((all) => ({ ...all, [situation]: { ...(all[situation] ?? defaultValues(situation)), [id]: v } }))}
              onStep={setStep}
              onReset={() => {
                setStep(1);
                setValues({});
                setChats({});
              }}
              onChat={onChat}
            />
          ) : (
            <Compare
              topic={topic}
              onTopic={setTopic}
              onUseCalculator={(s) => {
                openSituation(s);
                location.hash = "#calc";
              }}
            />
          )}
        </div>
      </main>
    </>
  );
}
