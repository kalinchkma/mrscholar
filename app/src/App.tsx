import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { listen } from "@tauri-apps/api/event";
import { getHealth, resetConnection } from "./lib/api";
import { filtersFromInterest, type OppFilters } from "./lib/filters";
import { runCollectionNow } from "./lib/collect";
import { startDeadlineAlerts } from "./lib/deadlineAlerts";
import { inTauri } from "./lib/tauri";
import { loadActiveInterest, needsOnboarding } from "./lib/onboarding";
import { applyTheme, storedTheme } from "./lib/theme";
import type { InterestProfile } from "./lib/types";
import { Button, ErrorBox, Loading } from "./components/ui";
import { ComingSoon } from "./screens/ComingSoon";
import { Home } from "./screens/Home";
import { Onboarding } from "./screens/Onboarding";
import { Professors } from "./screens/Professors";
import { Research } from "./screens/Research";
import { Sources } from "./screens/Sources";
import { Opportunities } from "./screens/Opportunities";
import { OpportunityDetail } from "./screens/OpportunityDetail";
import { ProfileScreen } from "./screens/Profile";
import { SettingsScreen } from "./screens/Settings";
import { Tracker } from "./screens/Tracker";

const GuideScreen = lazy(() => import("./screens/Guide"));

type Tab = "home" | "opportunities" | "tracker" | "guide" | "advisor" | "professors" | "research" | "sources" | "profile" | "settings";

const NAV: { tab: Tab; label: string }[] = [
  { tab: "home", label: "Home" },
  { tab: "opportunities", label: "Opportunities" },
  { tab: "tracker", label: "Tracker" },
  { tab: "guide", label: "Guide" },
  { tab: "advisor", label: "AI Advisor" },
  { tab: "professors", label: "Professors" },
  { tab: "research", label: "Research" },
  { tab: "sources", label: "Sources" },
  { tab: "profile", label: "Profile" },
  { tab: "settings", label: "Settings" },
];

const POLL_MS = 500;

type Boot =
  | { kind: "starting" }
  | { kind: "error"; message: string }
  | { kind: "onboarding" }
  | { kind: "ready"; interest: InterestProfile | null };

/** Wait for the backend, then decide between first-run onboarding and the app. */
function useBoot(): [Boot, (b: Boot) => void, () => void] {
  const [boot, setBoot] = useState<Boot>({ kind: "starting" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      try {
        const health = await getHealth();
        if (health.status !== "ok") throw new Error(`Backend status: ${health.status}`);
        const first = await needsOnboarding();
        const interest = first ? null : await loadActiveInterest();
        if (!cancelled) setBoot(first ? { kind: "onboarding" } : { kind: "ready", interest });
      } catch (e) {
        if (cancelled) return;
        if (e instanceof Error && e.name === "BackendNotReadyError") {
          timer = setTimeout(tick, POLL_MS);
        } else {
          resetConnection();
          setBoot({ kind: "error", message: e instanceof Error ? e.message : String(e) });
        }
      }
    };
    void tick();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [attempt]);

  const retry = useCallback(() => {
    setBoot({ kind: "starting" });
    setAttempt((n) => n + 1);
  }, []);
  return [boot, setBoot, retry];
}

export default function App() {
  const [boot, setBoot, retry] = useBoot();
  useEffect(() => applyTheme(storedTheme()), []);

  if (boot.kind === "starting")
    return (
      <main className="flex min-h-screen items-center justify-center">
        <Loading what="Starting MrScholar" />
      </main>
    );
  if (boot.kind === "error")
    return (
      <main className="mx-auto max-w-lg p-8">
        <h1 className="mb-3 text-2xl font-semibold">MrScholar</h1>
        <ErrorBox error={new Error(boot.message)} onRetry={retry} />
      </main>
    );
  if (boot.kind === "onboarding") return <Onboarding onDone={(interest) => setBoot({ kind: "ready", interest })} />;
  return <Shell interest={boot.interest} />;
}

function Shell({ interest: initialInterest }: { interest: InterestProfile | null }) {
  const [tab, setTab] = useState<Tab>("home");
  const [oppId, setOppId] = useState<number | null>(null);
  const [defaults, setDefaults] = useState(() => filtersFromInterest(initialInterest));
  const [filters, setFilters] = useState<OppFilters>(defaults);

  // The tray's "Run collection now" item emits this event.
  useEffect(() => {
    if (!inTauri()) return;
    let off: (() => void) | undefined;
    let gone = false;
    void listen("tray-run-collection", () => void runCollectionNow().catch(() => undefined)).then((fn) => {
      if (gone) fn();
      else off = fn;
    });
    return () => {
      gone = true;
      off?.();
    };
  }, []);

  // Desktop deadline alerts: on start and every 6 hours (no-op while notifications are off).
  useEffect(() => (inTauri() ? startDeadlineAlerts() : undefined), []);

  const go = (t: Tab) => {
    setOppId(null);
    setTab(t);
  };
  const open = (id: number) => {
    setOppId(id);
    setTab((t) => (t === "home" || t === "tracker" ? t : "opportunities"));
  };

  async function interestChanged() {
    try {
      const d = filtersFromInterest(await loadActiveInterest());
      setDefaults(d);
      setFilters(d);
    } catch {
      /* keep the current filters; the profile screen shows its own errors */
    }
  }

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-10 focus:bg-surface focus:p-2">Skip to content</a>
      <nav aria-label="Main" className="border-b border-line bg-surface p-2 md:w-52 md:shrink-0 md:border-r md:border-b-0 md:p-3">
        <p className="hidden px-2 pb-3 text-lg font-semibold md:block">MrScholar</p>
        <ul className="flex flex-wrap gap-1 md:flex-col">
          {NAV.map((n) => (
            <li key={n.tab}>
              <Button
                variant={tab === n.tab ? "primary" : "secondary"}
                className="w-full justify-start border-0 md:min-h-10"
                aria-current={tab === n.tab ? "page" : undefined}
                onClick={() => go(n.tab)}
              >
                {n.label}
              </Button>
            </li>
          ))}
        </ul>
      </nav>
      <main id="main" tabIndex={-1} className="min-w-0 flex-1 p-4 md:p-6">
        {oppId !== null && (tab === "home" || tab === "opportunities" || tab === "tracker") ? (
          <OpportunityDetail key={oppId} id={oppId} onBack={() => setOppId(null)} onTracker={() => go("tracker")} />
        ) : tab === "home" ? (
          <Home filters={filters} onOpen={open} onBrowse={() => go("opportunities")} />
        ) : tab === "opportunities" ? (
          <Opportunities filters={filters} setFilters={setFilters} defaults={defaults} onOpen={open} />
        ) : tab === "tracker" ? (
          <Tracker onOpen={open} />
        ) : tab === "guide" ? (
          <Suspense fallback={<Loading what="Loading guide" />}>
            <GuideScreen />
          </Suspense>
        ) : tab === "advisor" ? (
          <ComingSoon title="AI Advisor">Optional help from a local or cloud AI model: trends, personal strategy and questions about your data. Everything else in MrScholar works without it.</ComingSoon>
        ) : tab === "professors" ? (
          <Professors />
        ) : tab === "research" ? (
          <Research />
        ) : tab === "sources" ? (
          <Sources />
        ) : tab === "profile" ? (
          <ProfileScreen onInterestChanged={() => void interestChanged()} />
        ) : (
          <SettingsScreen />
        )}
      </main>
    </div>
  );
}
