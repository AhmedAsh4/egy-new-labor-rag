/**
 * Client for `POST /ask`: the Azure Static Web App's managed API (api/function_app.py,
 * VITE_API_URL="/api") or the Docker stack's FastAPI agent (src/api.py).
 *
 * Without VITE_API_URL the chat answers with a clearly labelled placeholder reply so the
 * UI can be tried offline. When the demo is busy (its free LLM quota is spent: HTTP 503)
 * or a visitor hit the hourly limit (429), the server's own message is shown as the reply.
 */
import type { Lang } from "../i18n/strings";

export interface AskResponse {
  answer: string;
  relatedQuestions: string[];
  /** True when the answer is the built-in placeholder, not the RAG service. */
  stub: boolean;
  /** True when the reply is the server's "busy" or "limit reached" message, not an answer. */
  notice?: boolean;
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
  if (res.status === 429 || res.status === 503) {
    const notice = parseNotice(await res.json().catch(() => null));
    if (notice) return notice;
  }
  if (!res.ok) throw new Error(`/ask returned ${res.status}`);
  const data: unknown = await res.json();
  return parseAskResponse(data);
}

/** The server's busy or rate-limit message ({detail}), or null if it sent none. */
export function parseNotice(data: unknown): AskResponse | null {
  const d = (data ?? {}) as { detail?: unknown; answer?: unknown };
  const text = typeof d.answer === "string" && d.answer.trim() ? d.answer : typeof d.detail === "string" && d.detail.trim() ? d.detail : null;
  return text ? { answer: text, relatedQuestions: [], stub: false, notice: true } : null;
}

export function parseAskResponse(data: unknown): AskResponse {
  const d = (data ?? {}) as { answer?: unknown; related_questions?: unknown };
  if (typeof d.answer !== "string" || !d.answer.trim()) throw new Error("/ask returned no answer");
  const related = Array.isArray(d.related_questions)
    ? d.related_questions.filter((q): q is string => typeof q === "string" && q.trim().length > 0).slice(0, 3)
    : [];
  return { answer: d.answer, relatedQuestions: related, stub: false };
}
