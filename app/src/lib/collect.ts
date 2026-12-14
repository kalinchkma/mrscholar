import { apiJson } from "./api";
import { jsonInit } from "./hooks";
import { notify } from "./notify";
import type { Page, RunLog } from "./types";

interface Status {
  running: boolean;
}

const POLL_MS = 2000;
const MAX_POLLS = 900;

/** Start a collection run, wait for it to finish, and notify when it found new opportunities. */
export async function runCollectionNow(sleep: (ms: number) => Promise<void> = (ms) => new Promise((r) => setTimeout(r, ms))): Promise<number> {
  await apiJson<{ run_id: number }>("/collect/run", jsonInit("POST", {}));
  for (let i = 0; i < MAX_POLLS; i++) {
    await sleep(POLL_MS);
    const s = await apiJson<Status>("/collect/status");
    if (!s.running) break;
  }
  const runs = await apiJson<Page<RunLog>>("/run-log?limit=1");
  const added = runs.items[0]?.new_count ?? 0;
  if (added > 0) await notify("Collection finished", `${added} new ${added === 1 ? "opportunity" : "opportunities"} found.`);
  return added;
}
