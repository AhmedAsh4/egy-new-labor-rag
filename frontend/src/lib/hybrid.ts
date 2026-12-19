/**
 * Hybrid search in the browser: BM25 (search.ts) fused with dense-vector ranks
 * by reciprocal rank fusion. The twin of src/hybrid.py; both replay
 * tests/data/hybrid_cases.json and must rank identically.
 *
 * The dense side needs two things that may be missing, and search falls back
 * to BM25 alone without either:
 *  - public/search-dense.json: article vectors from multilingual-e5-small,
 *    built offline by scripts/build_dense_index.py;
 *  - a query embedder: the same model run in the browser with Transformers.js
 *    (8-bit ONNX, ~118 MB, downloaded on first use and cached by the browser).
 */

import { search, type SearchHit, type SearchIndexData } from "./search";

export const RRF_K = 60;
export const DEPTH = 50;
const TIE = 1e-9;

export interface DenseData {
  version: number;
  model: string;
  browser_model?: string;
  query_prefix?: string;
  doc_prefix?: string;
  fingerprint?: string;
  dimensions: number;
  ids: string[];
  laws: string[];
  /** Article of each row when long articles are split into sub-chunks (default: the row id). */
  parents?: string[];
  /** Base64 int8, ids.length × dimensions, row-major. */
  vectors: string;
}

export interface DenseIndex {
  meta: Omit<DenseData, "ids" | "laws" | "vectors" | "parents">;
  ids: string[];
  laws: string[];
  parents: string[];
  vectors: Int8Array;
  norms: Float64Array;
  dimensions: number;
}

/** Higher score first; near-equal scores go to the lower position (as src/hybrid.py). */
const byScore = ([pa, a]: [number, number], [pb, b]: [number, number]) => (Math.abs(a - b) > TIE * Math.max(1, Math.abs(a)) ? b - a : pa - pb);

/** Fuse ranked id lists: score = Σ 1 / (k + rank). Ties go to the id earlier in `order` (default: first seen). */
export function rrf(rankings: string[][], order?: Map<string, number>, k = RRF_K): [string, number][] {
  const scores = new Map<string, number>();
  for (const ranking of rankings) ranking.forEach((id, i) => scores.set(id, (scores.get(id) ?? 0) + 1 / (k + i + 1)));
  const pos = order ?? new Map([...scores.keys()].map((id, i) => [id, i]));
  return [...scores.entries()]
    .map(([id, s]) => [pos.get(id) ?? pos.size, s, id] as [number, number, string])
    .sort((a, b) => byScore([a[0], a[1]], [b[0], b[1]]))
    .map(([, s, id]) => [id, s]);
}

export function parseDense(d: DenseData): DenseIndex {
  if (d.version !== 1) throw new Error(`Unsupported dense index version ${d.version}`);
  const bin = atob(d.vectors);
  const vectors = new Int8Array(bin.length);
  for (let i = 0; i < bin.length; i++) vectors[i] = (bin.charCodeAt(i) << 24) >> 24;
  if (vectors.length !== d.ids.length * d.dimensions) throw new Error("dense index: vector data does not match ids × dimensions");
  const norms = new Float64Array(d.ids.length);
  for (let r = 0; r < d.ids.length; r++) {
    let s = 0;
    for (let j = 0; j < d.dimensions; j++) s += vectors[r * d.dimensions + j] ** 2;
    norms[r] = Math.sqrt(s);
  }
  const { ids, laws, vectors: _v, parents, ...meta } = d;
  void _v;
  if (parents && parents.length !== ids.length) throw new Error("dense index: parents do not match ids");
  return { meta, ids, laws, parents: parents ?? ids, vectors, norms, dimensions: d.dimensions };
}

/** Articles ranked by their best row's cosine (sub-chunks dedupe to their article); ties go to the earlier first row. */
export function denseSearch(dense: DenseIndex, query: ArrayLike<number>, k = DEPTH, law: string | null = null): { id: string; score: number }[] {
  if (query.length !== dense.dimensions) throw new Error(`Query has ${query.length} dimensions, index has ${dense.dimensions}`);
  let qn = 0;
  for (let j = 0; j < query.length; j++) qn += query[j] * query[j];
  qn = Math.sqrt(qn);
  if (qn === 0) return [];
  const best = new Map<string, [number, number]>(); // parent -> [first row, best score]
  for (let r = 0; r < dense.ids.length; r++) {
    if (law !== null && dense.laws[r] !== law) continue;
    let dot = 0;
    const base = r * dense.dimensions;
    for (let j = 0; j < dense.dimensions; j++) dot += dense.vectors[base + j] * query[j];
    const score = dense.norms[r] ? dot / (qn * dense.norms[r]) : 0;
    const p = dense.parents[r];
    const cur = best.get(p);
    if (!cur) best.set(p, [r, score]);
    else if (score > cur[1]) cur[1] = score;
  }
  return [...best.values()]
    .sort(byScore)
    .slice(0, k)
    .map(([r, score]) => ({ id: dense.parents[r], score }));
}

const positions = new WeakMap<SearchIndexData, Map<string, number>>();
function positionOf(index: SearchIndexData) {
  let m = positions.get(index);
  if (!m) positions.set(index, (m = new Map(index.docs.map((d, i) => [d.id, i]))));
  return m;
}

/** BM25 fused with dense ranks; BM25 alone (its own scores) without vectors or a query vector. */
export function hybridSearch(index: SearchIndexData, dense: DenseIndex | null, query: string, queryVector: ArrayLike<number> | null, k = 5, law: string | null = null): SearchHit[] {
  if (!dense || !queryVector) return search(index, query, k, law);
  const pos = positionOf(index);
  const lex = search(index, query, DEPTH, law).map((h) => h.doc.id);
  const den = denseSearch(dense, queryVector, DEPTH, law)
    .map((h) => h.id)
    .filter((id) => pos.has(id));
  return rrf([lex, den], pos)
    .slice(0, k)
    .map(([id, score]) => ({ doc: index.docs[pos.get(id)!], score }));
}

let denseCache: Promise<DenseIndex | null> | null = null;

/** The article vectors, or null when none are published or they were built from other chunks. */
export function loadDenseIndex(fingerprint: string, url = `${import.meta.env.BASE_URL}search-dense.json`): Promise<DenseIndex | null> {
  denseCache ??= fetch(url)
    .then(async (r) => {
      if (!r.ok || !(r.headers.get("content-type") ?? "").includes("json")) return null;
      const d = parseDense((await r.json()) as DenseData);
      return d.meta.fingerprint && d.meta.fingerprint !== fingerprint ? null : d;
    })
    .catch(() => null);
  return denseCache;
}

export type QueryEmbedder = (text: string) => Promise<Float32Array>;

/** Transformers.js, pinned, loaded only when meaning search is switched on (keeps it out of the main bundle and npm install). */
const TRANSFORMERS_URL = "https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2";

interface FeatureExtractor {
  (text: string, opts: { pooling: "mean"; normalize: boolean }): Promise<{ data: Float32Array }>;
}

const embedders = new Map<string, Promise<QueryEmbedder>>();

/** Downloads the query model once (~118 MB at 8-bit) and returns an embed function. */
export function loadQueryEmbedder(dense: DenseIndex, onProgress?: (fraction: number) => void): Promise<QueryEmbedder> {
  const model = dense.meta.browser_model ?? "Xenova/multilingual-e5-small";
  const prefix = dense.meta.query_prefix ?? "query: ";
  let p = embedders.get(model);
  if (!p) {
    p = (async () => {
      const tf = (await import(/* @vite-ignore */ TRANSFORMERS_URL)) as {
        pipeline: (task: string, model: string, opts: object) => Promise<FeatureExtractor>;
      };
      const loaded = new Map<string, [number, number]>();
      const extract = await tf.pipeline("feature-extraction", model, {
        dtype: "q8",
        progress_callback: (e: { status: string; file?: string; loaded?: number; total?: number }) => {
          if (e.status !== "progress" || !e.file || !e.total) return;
          loaded.set(e.file, [e.loaded ?? 0, e.total]);
          let a = 0;
          let b = 0;
          for (const [x, y] of loaded.values()) {
            a += x;
            b += y;
          }
          onProgress?.(b ? a / b : 0);
        },
      });
      return async (text: string) => (await extract(prefix + text, { pooling: "mean", normalize: true })).data;
    })();
    p.catch(() => embedders.delete(model));
    embedders.set(model, p);
  }
  return p;
}
