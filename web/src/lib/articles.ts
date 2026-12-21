import { useEffect, useState } from "react";
import { loadSearchIndex, type SearchDoc } from "./search";

/**
 * Law 14/2025 article texts by number, read from the static search index the
 * Search tab already uses. Empty until it loads; stays empty if it fails.
 */
export function useLawArticles(): Map<string, SearchDoc> {
  const [byNumber, setByNumber] = useState<Map<string, SearchDoc>>(new Map());
  useEffect(() => {
    let live = true;
    loadSearchIndex()
      .then((idx) => {
        if (!live) return;
        const m = new Map<string, SearchDoc>();
        for (const d of idx.docs) if (d.law === "14/2025") m.set(d.kind === "issuance" ? `issuance-${d.number}` : String(d.number), d);
        setByNumber(m);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);
  return byNumber;
}
