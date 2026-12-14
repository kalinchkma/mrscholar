import { useEffect, useState } from "react";
import { getHealth, resetConnection, type Health } from "./lib/api";

type Status =
  | { kind: "starting" }
  | { kind: "ok"; health: Health }
  | { kind: "error"; message: string };

const POLL_MS = 5000;
const STARTING_POLL_MS = 500;

export default function App() {
  const [status, setStatus] = useState<Status>({ kind: "starting" });

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;

    const tick = async () => {
      let next: Status;
      try {
        const health = await getHealth();
        next = health.status === "ok" ? { kind: "ok", health } : { kind: "error", message: `status: ${health.status}` };
      } catch (e) {
        if (e instanceof Error && e.name === "BackendNotReadyError") {
          next = { kind: "starting" };
        } else {
          resetConnection();
          next = { kind: "error", message: e instanceof Error ? e.message : String(e) };
        }
      }
      if (cancelled) return;
      setStatus(next);
      timer = setTimeout(tick, next.kind === "starting" ? STARTING_POLL_MS : POLL_MS);
    };

    void tick();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, []);

  return (
    <main className="min-h-screen flex flex-col items-center justify-center gap-4 bg-slate-50 text-slate-900">
      <h1 className="text-3xl font-semibold">MrScholar</h1>
      <p
        role="status"
        className={
          status.kind === "ok"
            ? "text-green-700"
            : status.kind === "error"
              ? "text-red-700"
              : "text-slate-500"
        }
      >
        {status.kind === "starting" && "Backend: starting..."}
        {status.kind === "ok" && `Backend: ok (v${status.health.version}, db ${status.health.db})`}
        {status.kind === "error" && `Backend error: ${status.message}`}
      </p>
    </main>
  );
}
