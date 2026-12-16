/**
 * Client for the FastAPI `POST /ask` endpoint (src/api.py).
 *
 * Set VITE_API_URL to the API's base URL to use it. Without it the chat answers
 * with a clearly labelled placeholder reply so the UI can be tried offline.
 */
import type { Lang } from "../i18n/strings";

export interface AskResponse {
  answer: string;
  relatedQuestions: string[];
  /** True when the answer is the built-in placeholder, not the RAG service. */
  stub: boolean;
}

const BASE = (import.meta.env.VITE_API_URL ?? "").trim().replace(/\/+$/, "");
const TIMEOUT_MS = 60_000;

export const apiConfigured = BASE.length > 0;

const STUB_ANSWER: Record<Lang, string> = {
  ar: "رد تجريبي: لما الخدمة تتوصل، المساعد هيجاوب على سؤالك من نصوص القانون ويقولك لو فيه معلومة ناقصة ممكن تغيّر الإجابة.",
  en: "Placeholder reply: once the service is connected, the assistant answers from the law's text and tells you if a missing fact would change the answer.",
};

/**
 * Asks a follow-up question. `context` is a short description of the user's
 * situation, sent ahead of the question because /ask takes one query string.
 */
export async function ask(question: string, context: string, lang: Lang, signal?: AbortSignal): Promise<AskResponse> {
  if (!apiConfigured) {
    await new Promise((r) => setTimeout(r, 600));
    return { answer: STUB_ANSWER[lang], relatedQuestions: [], stub: true };
  }

  const query = context ? `${context}: ${question}` : question;
  const timeout = AbortSignal.timeout(TIMEOUT_MS);
  const res = await fetch(`${BASE}/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query }),
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  });
  if (!res.ok) throw new Error(`/ask returned ${res.status}`);
  const data: unknown = await res.json();
  return parseAskResponse(data);
}

export function parseAskResponse(data: unknown): AskResponse {
  const d = (data ?? {}) as { answer?: unknown; related_questions?: unknown };
  if (typeof d.answer !== "string" || !d.answer.trim()) throw new Error("/ask returned no answer");
  const related = Array.isArray(d.related_questions)
    ? d.related_questions.filter((q): q is string => typeof q === "string" && q.trim().length > 0).slice(0, 3)
    : [];
  return { answer: d.answer, relatedQuestions: related, stub: false };
}
