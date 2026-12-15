import { useCallback, useEffect, useState } from "react";
import { apiJson } from "../../lib/api";
import { directoryQuery, PAGE_SIZE, type DirectoryFilters, type ProfessorFull } from "../../lib/professorDirectory";
import type { Page } from "../../lib/types";

interface State {
  key: string;
  items: ProfessorFull[];
  total: number;
  error?: Error;
}

/** GET /professors a page at a time: a filter change starts over, loadMore appends the next page. */
export function usePagedProfessors(filters: DirectoryFilters) {
  const first = directoryQuery(filters, PAGE_SIZE, 0);
  const [nonce, setNonce] = useState(0);
  const [state, setState] = useState<State | null>(null);
  const [more, setMore] = useState<{ busy: boolean; error?: Error }>({ busy: false });
  const key = `${nonce}|${first}`;

  useEffect(() => {
    let cancelled = false;
    apiJson<Page<ProfessorFull>>(`/professors${first}`)
      .then((p) => !cancelled && setState({ key, items: p.items, total: p.total }))
      .catch((e: unknown) => !cancelled && setState({ key, items: [], total: 0, error: e instanceof Error ? e : new Error(String(e)) }));
    return () => {
      cancelled = true;
    };
  }, [key, first]);

  const fresh = state?.key === key ? state : null;
  const loadMore = useCallback(async () => {
    if (!fresh) return;
    setMore({ busy: true });
    try {
      const p = await apiJson<Page<ProfessorFull>>(`/professors${directoryQuery(filters, PAGE_SIZE, fresh.items.length)}`);
      setState((s) => (s && s.key === key ? { ...s, items: [...s.items, ...p.items.filter((n) => !s.items.some((o) => o.id === n.id))], total: p.total } : s));
      setMore({ busy: false });
    } catch (e) {
      setMore({ busy: false, error: e instanceof Error ? e : new Error(String(e)) });
    }
  }, [fresh, filters, key]);

  return {
    loading: !fresh,
    error: fresh?.error,
    items: fresh?.items ?? [],
    total: fresh?.total ?? 0,
    loadingMore: more.busy,
    moreError: more.error,
    loadMore,
    reload: useCallback(() => setNonce((n) => n + 1), []),
  };
}
