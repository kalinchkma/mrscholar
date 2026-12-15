import { useCallback, useEffect, useState } from "react";
import { listDocuments, type AdvisorDocument, type DocumentKind, type Source } from "../../lib/advisor";

export function errorText(e: unknown): string {
  return e instanceof Error ? e.message : "Something went wrong. Try again.";
}

/** Where a readiness gap button goes; the app maps it to a tab. */
export type AdvisorTab = "profile" | "sources";
export type OnNavigate = (tab: AdvisorTab) => void;
export const tabFor = (where: string): AdvisorTab => (where === "profile" ? "profile" : "sources");

/** Called when the user clicks a source chip or [O12] tag; the app decides where it goes. */
export type OpenSource = (s: Source) => void;

export interface DocsState {
  docs: AdvisorDocument[];
  loading: boolean;
  error: string;
  reload: () => void;
  /** Add or replace a document, newest first. */
  upsert: (d: AdvisorDocument) => void;
  remove: (id: number) => void;
}

/** The saved documents of one kind, newest first. */
export function useDocuments(kind: DocumentKind): DocsState {
  const [docs, setDocs] = useState<AdvisorDocument[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    let gone = false;
    listDocuments(kind)
      .then((d) => {
        if (gone) return;
        setDocs(d);
        setError("");
      })
      .catch((e: unknown) => !gone && setError(errorText(e)))
      .finally(() => !gone && setLoading(false));
    return () => {
      gone = true;
    };
  }, [kind, nonce]);

  const reload = useCallback(() => {
    setLoading(true);
    setNonce((n) => n + 1);
  }, []);
  const upsert = useCallback((d: AdvisorDocument) => setDocs((cur) => (cur.some((x) => x.id === d.id) ? cur.map((x) => (x.id === d.id ? d : x)) : [d, ...cur])), []);
  const remove = useCallback((id: number) => setDocs((cur) => cur.filter((x) => x.id !== id)), []);
  return { docs, loading, error, reload, upsert, remove };
}
