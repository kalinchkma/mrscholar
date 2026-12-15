import { useCallback, useState } from "react";
import { bulkTrack, loadTrackedIds, trackSummary, type BulkTrackResult } from "../../lib/tracking";

export interface BulkTrackState {
  busy: boolean;
  /** Result line of the last run, or the error that stopped it. */
  message: { ok: boolean; text: string } | null;
  /** Runs the bulk track and resolves with the result (null if it could not start). */
  run: (ids: number[]) => Promise<BulkTrackResult | null>;
  dismiss: () => void;
}

/** Bulk "track selected": loads the tracked ids fresh, then creates the missing ones four at a time. */
export function useBulkTrack(onDone?: (r: BulkTrackResult) => void): BulkTrackState {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<BulkTrackState["message"]>(null);
  const run = useCallback(
    async (ids: number[]) => {
      setBusy(true);
      setMessage(null);
      try {
        const r = await bulkTrack(ids, await loadTrackedIds());
        setMessage({ ok: r.failed === 0, text: trackSummary(r) });
        onDone?.(r);
        return r;
      } catch (e) {
        setMessage({ ok: false, text: `Could not track: ${e instanceof Error ? e.message : String(e)}` });
        return null;
      } finally {
        setBusy(false);
      }
    },
    [onDone],
  );
  return { busy, message, run, dismiss: () => setMessage(null) };
}
