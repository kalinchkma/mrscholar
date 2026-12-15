import { useState } from "react";
import { Bookmark, X } from "lucide-react";
import { apiFetch, apiJson } from "../../lib/api";
import { jsonInit, useApiQuery } from "../../lib/hooks";
import { researchErrorMessage } from "../../lib/research";
import { isPaperSearch, restoreSearch, savedSearchBody, type SearchState } from "../../lib/researchExtras";
import type { SavedSearchRow } from "../../lib/types-research";
import type { Page } from "../../lib/types";
import { Button } from "../../components/ui";
import { InlineError } from "../parts";

/** Save the current paper search and re-run saved ones from chips. Stored in /saved-searches. */
export function SavedSearches({ current, canSave, onRun }: { current: SearchState; canSave: boolean; onRun: (s: SearchState) => void }) {
  const list = useApiQuery<Page<SavedSearchRow>>("/saved-searches?limit=200");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const saved = (list.data?.items ?? []).filter(isPaperSearch);

  async function save() {
    setBusy(true);
    setError("");
    try {
      await apiJson<SavedSearchRow>("/saved-searches", jsonInit("POST", savedSearchBody(current)));
      list.reload();
    } catch (e) {
      setError(researchErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  async function remove(row: SavedSearchRow) {
    setError("");
    try {
      await apiFetch(`/saved-searches/${row.id}`, { method: "DELETE" });
      list.reload();
    } catch (e) {
      setError(researchErrorMessage(e));
    }
  }

  return (
    <section aria-label="Saved searches" className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button disabled={!canSave || busy} onClick={() => void save()}><Bookmark className="size-4" aria-hidden="true" />{busy ? "Saving..." : "Save search"}</Button>
        {list.loading && <span className="text-sm text-muted">Loading saved searches...</span>}
        {list.error && <span className="text-sm text-warn">Saved searches could not be loaded. <button type="button" className="underline" onClick={list.reload}>Retry</button></span>}
        {saved.length > 0 && (
          <ul aria-label="Saved search list" className="flex flex-wrap gap-2">
            {saved.map((row) => (
              <li key={row.id} className="flex items-center rounded-full border border-line bg-surface-2 text-sm">
                <button type="button" className="max-w-56 truncate rounded-l-full px-3 py-1 hover:bg-surface" title={`Run: ${row.name}`} onClick={() => onRun(restoreSearch(row))}>{row.name}</button>
                <button type="button" className="rounded-r-full px-2 py-1 text-muted hover:text-fg" aria-label={`Delete saved search ${row.name}`} onClick={() => void remove(row)}><X className="size-3.5" aria-hidden="true" /></button>
              </li>
            ))}
          </ul>
        )}
      </div>
      {!list.loading && !list.error && saved.length === 0 && <p className="text-xs text-muted">Saved searches appear here as chips you can run again.</p>}
      {error && <InlineError>{error}</InlineError>}
    </section>
  );
}
