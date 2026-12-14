import { apiJson } from "./api";
import { jsonInit } from "./hooks";

/** Start a collection run (POST /collect/run). The run shows up as a "collect" job in the task list. */
export const startCollection = (): Promise<{ run_id: number }> => apiJson<{ run_id: number }>("/collect/run", jsonInit("POST", {}));
