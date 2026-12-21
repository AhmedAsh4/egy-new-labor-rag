/**
 * Keyword search (BM25) over both labour laws, run entirely in the browser.
 *
 * The index is a static file built by `python -m scripts.build_search_index`
 * (public/search-index.json, no model and no API key). This file must
 * tokenize and score exactly like src/lexical.py: the test in
 * __tests__/search.test.ts replays queries whose Python results are stored in
 * tests/data/search_cases.json.
 */

export interface SearchDoc {
  id: string;
  law: "14/2025" | "12/2003";
  kind: "article" | "issuance";
  number: number;
  label_ar: string;
  label_en: string;
  sections: string[];
  text: string;
  len: number;
}

export interface SearchIndexData {
  version: number;
  fingerprint: string;
  k1: number;
  b: number;
  avgdl: number;
  docs: SearchDoc[];
  /** term → flat [docIndex, termFrequency, docIndex, termFrequency, ...] */
  terms: Record<string, number[]>;
}

export interface SearchHit {
  doc: SearchDoc;
  score: number;
}

const DIACRITICS = /[\u064b-\u065f\u0670\u0640]/g;
const CHAR_MAP: Record<string, string> = {
  "أ": "ا",
  "إ": "ا",
  "آ": "ا",
  "ٱ": "ا",
  "ى": "ي",
  "ی": "ي",
  "ئ": "ي",
  "ؤ": "و",
  "ة": "ه",
  "ک": "ك",
};
for (let i = 0; i < 10; i++) {
  CHAR_MAP[String.fromCharCode(0x0660 + i)] = String(i);
  CHAR_MAP[String.fromCharCode(0x06f0 + i)] = String(i);
}
const MAPPED = new RegExp(`[${Object.keys(CHAR_MAP).join("")}]`, "g");
const TOKEN = /[\u0621-\u064a]+|[a-z0-9]+/g;

const PREFIXES = ["وال", "بال", "كال", "فال", "لل", "ال"];
const SUFFIXES = ["ها", "ان", "ات", "ون", "ين", "يه", "ه", "ي"];

export function normalizeSearch(text: string): string {
  return text
    .normalize("NFKC")
    .toLowerCase()
    .replace(DIACRITICS, "")
    .replace(MAPPED, (c) => CHAR_MAP[c]);
}

const STOPWORDS = new Set(
  `في من على الي الى عن او و ف ما لا لم لن ان اذا اذ هذا هذه ذلك تلك التي الذي الذين اللذين كل مع بعد قبل عند
   به بها له لها لهم هو هي هم كان كانت يكون تكون قد ثم حتى بين غير ايه ازاي ليه امتي فين اللي دي ده انا انت`
    .split(/\s+/)
    .filter(Boolean)
    .map(normalizeSearch),
);

/** Particles that take an attached pronoun (فيها, منه, عليه, كلها, غيره, انها): those forms are function words too. */
const PRONOUN_HOSTS = new Set("في من عن على الى مع كل غير بين ان كان عند بعد قبل لدى".split(" ").map(normalizeSearch));
const PRONOUN_SUFFIXES = ["هما", "هم", "هن", "ها", "ه"];

/**
 * A stopword, possibly with a leading و/ف and, after a particle, an attached pronoun.
 * Checked on the word itself, never on its stem: stems of content words can equal a
 * stopword (هيئة -> هييه -> هي, مائة -> مايه -> ما). Twin of is_stopword in src/lexical.py.
 */
export function isStopword(token: string): boolean {
  if (STOPWORDS.has(token)) return true;
  if (token.length >= 3 && "وف".includes(token[0]) && STOPWORDS.has(token.slice(1))) return true;
  const forms = [token];
  if (token.length >= 4 && "وف".includes(token[0])) forms.push(token.slice(1));
  return forms.some((t) => PRONOUN_SUFFIXES.some((p) => t.endsWith(p) && PRONOUN_HOSTS.has(t.slice(0, -p.length))));
}

const isAscii = (s: string) => /^[\x00-\x7f]*$/.test(s);

export function stem(token: string): string {
  if (isAscii(token)) return token;
  let t = token;
  if (t.length >= 4 && t.startsWith("و")) t = t.slice(1);
  for (const p of PREFIXES) {
    if (t.startsWith(p) && t.length - p.length >= 2) {
      t = t.slice(p.length);
      break;
    }
  }
  for (const s of SUFFIXES) {
    if (t.endsWith(s) && t.length - s.length >= 2) t = t.slice(0, -s.length);
  }
  return t;
}

export function tokenize(text: string): string[] {
  const out: string[] = [];
  for (const tok of normalizeSearch(text).match(TOKEN) ?? []) {
    if (isStopword(tok)) continue;
    const s = stem(tok);
    if (s) out.push(s);
  }
  return out;
}

const TIE = 1e-9;

export function search(index: SearchIndexData, query: string, k = 5, law: string | null = null): SearchHit[] {
  const n = index.docs.length;
  const scores = new Map<number, number>();
  for (const term of new Set(tokenize(query))) {
    const postings = index.terms[term];
    if (!postings) continue;
    const df = postings.length / 2;
    const idf = Math.log(1 + (n - df + 0.5) / (df + 0.5));
    for (let i = 0; i < postings.length; i += 2) {
      const doc = postings[i];
      const tf = postings[i + 1];
      if (law !== null && index.docs[doc].law !== law) continue;
      const norm = index.k1 * (1 - index.b + (index.b * index.docs[doc].len) / index.avgdl);
      scores.set(doc, (scores.get(doc) ?? 0) + (idf * tf * (index.k1 + 1)) / (tf + norm));
    }
  }
  return [...scores.entries()]
    .sort(([da, a], [db, b]) => (Math.abs(a - b) > TIE * Math.max(1, Math.abs(a)) ? b - a : da - db))
    .slice(0, k)
    .map(([doc, score]) => ({ doc: index.docs[doc], score }));
}

let cached: Promise<SearchIndexData> | null = null;

/** Fetch the static index once (about 180 KB gzipped). */
export function loadSearchIndex(url = `${import.meta.env.BASE_URL}search-index.json`): Promise<SearchIndexData> {
  cached ??= fetch(url).then((r) => {
    if (!r.ok) throw new Error(`search index: HTTP ${r.status}`);
    return r.json() as Promise<SearchIndexData>;
  });
  cached.catch(() => {
    cached = null; // let a later search retry
  });
  return cached;
}
