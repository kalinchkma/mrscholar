import { useCallback, useEffect, useState } from "react";
import { apiJson } from "./api";

export interface Query<T> {
  data: T | undefined;
  error: Error | undefined;
  loading: boolean;
  reload: () => void;
}

/** GET a path from the backend. Pass null to skip. Re-fetches when the path changes or reload() is called. */
export function useApiQuery<T>(path: string | null): Query<T> {
  const [nonce, setNonce] = useState(0);
  const [res, setRes] = useState<{ key: string; data?: T; error?: Error } | null>(null);
  const key = path === null ? null : `${nonce}|${path}`;

  useEffect(() => {
    if (key === null || path === null) return;
    let cancelled = false;
    apiJson<T>(path)
      .then((data) => !cancelled && setRes({ key, data }))
      .catch((e: unknown) => !cancelled && setRes({ key, error: e instanceof Error ? e : new Error(String(e)) }));
    return () => {
      cancelled = true;
    };
  }, [key, path]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const fresh = key !== null && res?.key === key ? res : null;
  return { data: fresh?.data, error: fresh?.error, loading: key !== null && !fresh, reload };
}

export function jsonInit(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}
