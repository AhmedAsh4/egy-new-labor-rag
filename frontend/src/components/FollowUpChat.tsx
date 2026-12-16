import { useEffect, useRef, useState, type FormEvent } from "react";
import { useI18n } from "../i18n/context";
import { SITUATION_INFO, type Situation } from "../data/situations";
import type { ArticleRef } from "../data/placeholder/articles";
import { ask } from "../lib/api";
import { formatNumber } from "../lib/format";
import { ExampleTag } from "./ExampleTag";
import { RichText } from "./RichText";

export interface ChatMessage {
  role: "user" | "assistant";
  text: string;
  /** Placeholder reply from the built-in stub, not the RAG service. */
  stub?: boolean;
  related?: string[];
}

export type ChatUpdate = (fn: (prev: ChatMessage[]) => ChatMessage[]) => void;

const MAX_QUESTION = 2000;

interface Props {
  situation: Situation;
  messages: ChatMessage[];
  onMessages: ChatUpdate;
  /** Article shown on placeholder replies. */
  citation?: ArticleRef;
}

export function FollowUpChat({ situation, messages, onMessages, citation }: Props) {
  const { t, pick, lang } = useI18n();
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);

  useEffect(() => () => abort.current?.abort(), []);

  const lastRelated = [...messages].reverse().find((m) => m.role === "assistant")?.related;
  const chips = lastRelated?.length ? lastRelated : SITUATION_INFO[situation].suggestions.map(pick);

  async function send(question: string, retrying = false) {
    const q = question.trim().slice(0, MAX_QUESTION);
    if (!q || pending) return;
    if (!retrying) onMessages((prev) => [...prev, { role: "user", text: q }]);
    setDraft("");
    setFailed(null);
    setPending(true);
    abort.current = new AbortController();
    try {
      const res = await ask(q, pick(SITUATION_INFO[situation].title), lang, abort.current.signal);
      onMessages((prev) => [...prev, { role: "assistant", text: res.answer, stub: res.stub, related: res.relatedQuestions }]);
    } catch (e) {
      if ((e as Error).name === "AbortError") return;
      setFailed(q);
    } finally {
      setPending(false);
    }
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    void send(draft);
  };

  return (
    <div className="panel chat">
      <h3 id="chat-title">{t("chatH")}</h3>
      <div className="msgs" aria-live="polite" aria-relevant="additions">
        {messages.map((m, i) =>
          m.role === "user" ? (
            <div key={i} className="m u" dir="auto">
              {m.text}
            </div>
          ) : (
            <div key={i} className="m a" dir="auto">
              {m.stub && (
                <span className="tag stub-tag">{t("stubBadge")}</span>
              )}
              <RichText text={m.text} />
              {m.stub && citation && (
                <span className="cite">
                  {t("article")} {formatNumber(lang, Number(citation.number))} <ExampleTag show={citation.placeholder} />
                </span>
              )}
            </div>
          ),
        )}
        {pending && <div className="typing">{t("thinking")}</div>}
        {failed && (
          <div className="warn" role="alert">
            {t("chatError")}{" "}
            <button className="btn link" type="button" onClick={() => void send(failed, true)}>
              {t("retry")}
            </button>
          </div>
        )}
      </div>
      <div className="chips">
        {chips.map((q) => (
          <button key={q} type="button" className="chip" dir="auto" disabled={pending} onClick={() => void send(q)}>
            {q}
          </button>
        ))}
      </div>
      <form className="ask" onSubmit={onSubmit} aria-labelledby="chat-title">
        <label htmlFor="ask-input" className="sr-only">
          {t("chatLabel")}
        </label>
        <input
          id="ask-input"
          value={draft}
          maxLength={MAX_QUESTION}
          placeholder={t("chatPlaceholder")}
          autoComplete="off"
          dir="auto"
          onChange={(e) => setDraft(e.target.value)}
        />
        <button className="btn pri" type="submit" disabled={pending || !draft.trim()}>
          {t("send")}
        </button>
      </form>
    </div>
  );
}
