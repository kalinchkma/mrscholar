import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { listen } from "@tauri-apps/api/event";
import { apiJson, getHealth, resetConnection } from "./lib/api";
import { filtersFromInterest, type OppFilters } from "./lib/filters";
import { useResolvedFilters } from "./lib/useResolvedFilters";
import { startCollection } from "./lib/collect";
import { notify } from "./lib/notify";
import { resultNumber } from "./lib/tasks";
import { TasksProvider, useTasks } from "./lib/TasksProvider";
import { TasksIndicator } from "./components/TasksIndicator";
import { useNotifications } from "./lib/notifications";
import { inTauri } from "./lib/tauri";
import { loadActiveInterest, needsOnboarding } from "./lib/onboarding";
import { applyTheme, storedTheme, THEME_EVENT, watchSystemTheme, type ThemeChoice } from "./lib/theme";
import { jsonInit } from "./lib/hooks";
import { TitleBar } from "./components/TitleBar";
import { BookOpen, FlaskConical, GraduationCap, Home as HomeIcon, ListChecks, Monitor, Moon, Rss, Search, Settings as SettingsIcon, Sparkles, Sun, User, type LucideIcon } from "lucide-react";
import { DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { cn } from "@/lib/utils";
import type { InterestProfile } from "./lib/types";
import { ErrorBox, Loading } from "./components/ui";
import { Advisor } from "./screens/Advisor";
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

const NAV: { tab: Tab; label: string; Icon: LucideIcon }[] = [
  { tab: "home", label: "Home", Icon: HomeIcon },
  { tab: "opportunities", label: "Opportunities", Icon: Search },
  { tab: "tracker", label: "Tracker", Icon: ListChecks },
  { tab: "guide", label: "Guide", Icon: BookOpen },
  { tab: "advisor", label: "AI Advisor", Icon: Sparkles },
  { tab: "professors", label: "Professors", Icon: GraduationCap },
  { tab: "research", label: "Research", Icon: FlaskConical },
  { tab: "sources", label: "Sources", Icon: Rss },
  { tab: "profile", label: "Profile", Icon: User },
  { tab: "settings", label: "Settings", Icon: SettingsIcon },
];

const THEME_UI: Record<ThemeChoice, { label: string; Icon: LucideIcon }> = {
  system: { label: "System", Icon: Monitor },
  light: { label: "Light", Icon: Sun },
  dark: { label: "Dark", Icon: Moon },
};

function ThemeToggle() {
  const [theme, setTheme] = useState<ThemeChoice>(storedTheme);
  // The Settings screen also changes the theme; applyTheme announces every change.
  useEffect(() => {
    const on = () => setTheme(storedTheme());
    window.addEventListener(THEME_EVENT, on);
    return () => window.removeEventListener(THEME_EVENT, on);
  }, []);
  const { label, Icon } = THEME_UI[theme];
  function choose(v: string) {
    const next = v as ThemeChoice;
    applyTheme(next);
    apiJson(`/settings/theme`, jsonInit("PUT", { value: next })).catch(() => undefined);
  }
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon" aria-label={`Theme: ${label}`} title={`Theme: ${label}`} className="text-muted">
          <Icon aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuRadioGroup value={theme} onValueChange={choose}>
          {(Object.keys(THEME_UI) as ThemeChoice[]).map((k) => {
            const I = THEME_UI[k].Icon;
            return (
              <DropdownMenuRadioItem key={k} value={k}>
                <I aria-hidden />
                {THEME_UI[k].label}
              </DropdownMenuRadioItem>
            );
          })}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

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

/** Full-window column: custom title bar, then the content, which scrolls on its own. */
function Frame({ title, children }: { title?: string; children: React.ReactNode }) {
  return (
    <div className="flex h-screen flex-col overflow-hidden">
      <TitleBar title={title} />
      {children}
    </div>
  );
}

export default function App() {
  const [boot, setBoot, retry] = useBoot();
  useEffect(() => {
    applyTheme(storedTheme());
    return watchSystemTheme();
  }, []);

  if (boot.kind === "starting")
    return (
      <Frame>
        <main className="flex min-h-0 flex-1 items-center justify-center">
          <Loading what="Starting MrScholar" />
        </main>
      </Frame>
    );
  if (boot.kind === "error")
    return (
      <Frame>
        <main className="mx-auto min-h-0 w-full max-w-lg flex-1 overflow-y-auto p-8">
          <h1 className="mb-3 text-2xl font-semibold">MrScholar</h1>
          <ErrorBox error={new Error(boot.message)} onRetry={retry} />
        </main>
      </Frame>
    );
  if (boot.kind === "onboarding")
    return (
      <Frame title="Welcome">
        <div className="min-h-0 flex-1 overflow-y-auto">
          <Onboarding onDone={(interest) => setBoot({ kind: "ready", interest })} />
        </div>
      </Frame>
    );
  return <Shell interest={boot.interest} />;
}

function Shell({ interest }: { interest: InterestProfile | null }) {
  return (
    <TasksProvider>
      <ShellBody interest={interest} />
    </TasksProvider>
  );
}

function ShellBody({ interest: initialInterest }: { interest: InterestProfile | null }) {
  const { onJobDone, refresh } = useTasks();
  const [tab, setTab] = useState<Tab>("home");
  const [oppId, setOppId] = useState<number | null>(null);
  const [defaults, setDefaults] = useState(() => filtersFromInterest(initialInterest));
  const [filters, setFilters] = useState<OppFilters>(defaults);
  useResolvedFilters(filters, setFilters);

  // The tray's "Run collection now" item emits this event.
  useEffect(() => {
    if (!inTauri()) return;
    let off: (() => void) | undefined;
    let gone = false;
    const onTray = () => {
      const off = onJobDone("collect", (job) => {
        off();
        const added = resultNumber(job, "new") ?? 0;
        if (added > 0) void notify("Collection finished", `${added} new ${added === 1 ? "opportunity" : "opportunities"} found.`);
      });
      startCollection()
        .then(() => refresh())
        .catch(() => off());
    };
    void listen("tray-run-collection", onTray).then((fn) => {
      if (gone) fn();
      else off = fn;
    });
    return () => {
      gone = true;
      off?.();
    };
  }, [onJobDone, refresh]);

  // Desktop deadline and strong-match notifications: on start and every 6 hours (no-op while off).
  useNotifications();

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
    <Frame title={NAV.find((n) => n.tab === tab)?.label}>
    <div className="flex min-h-0 flex-1 flex-col md:flex-row">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-10 focus:bg-surface focus:p-2">Skip to content</a>
      <nav aria-label="Main" className="flex flex-col border-b border-sidebar-border bg-sidebar p-2 md:w-56 md:shrink-0 md:overflow-y-auto md:border-r md:border-b-0 md:p-3">
        <ul className="flex flex-wrap gap-1 md:flex-1 md:flex-col">
          {NAV.map(({ tab: t, label, Icon }) => {
            const active = tab === t;
            return (
              <li key={t}>
                <button
                  type="button"
                  aria-current={active ? "page" : undefined}
                  onClick={() => go(t)}
                  className={cn(
                    "flex min-h-10 w-full items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                    active ? "bg-surface-2 text-fg" : "text-muted hover:bg-surface-2 hover:text-fg",
                  )}
                >
                  <Icon className={cn("size-4 shrink-0", active && "text-sidebar-primary")} aria-hidden />
                  {label}
                  {active && <span aria-hidden className="ml-auto size-1.5 rounded-full bg-accent" />}
                </button>
              </li>
            );
          })}
        </ul>
        <Separator className="my-2 hidden md:block" />
        <div className="mt-2 flex items-center justify-between px-1 md:mt-0">
          <span className="px-2 font-mono text-xs tracking-[0.08em] text-muted uppercase">Theme</span>
          <ThemeToggle />
        </div>
        <div className="mt-1 flex items-center justify-between px-1">
          <span className="px-2 font-mono text-xs tracking-[0.08em] text-muted uppercase">Tasks</span>
          <TasksIndicator />
        </div>
      </nav>
      <main id="main" tabIndex={-1} className="min-h-0 min-w-0 flex-1 overflow-y-auto p-4 md:p-6">
        {oppId !== null && (tab === "home" || tab === "opportunities" || tab === "tracker") ? (
          <OpportunityDetail key={oppId} id={oppId} onBack={() => setOppId(null)} onTracker={() => go("tracker")} onOpenOpportunity={setOppId} />
        ) : tab === "home" ? (
          <Home filters={filters} onOpen={open} onBrowse={() => go("opportunities")} onOpenSources={() => go("sources")} />
        ) : tab === "opportunities" ? (
          <Opportunities filters={filters} setFilters={setFilters} defaults={defaults} onOpen={open} />
        ) : tab === "tracker" ? (
          <Tracker onOpen={open} />
        ) : tab === "guide" ? (
          <Suspense fallback={<Loading what="Loading guide" />}>
            <GuideScreen />
          </Suspense>
        ) : tab === "advisor" ? (
          <Advisor
            onOpenSettings={() => go("settings")}
            onNavigate={(t) => go(t)}
            onOpenSource={(s) =>
              s.kind === "opportunity" ? open(s.id) : go(s.kind === "professor" ? "professors" : "research")
            }
          />
        ) : tab === "professors" ? (
          <Professors />
        ) : tab === "research" ? (
          <Research />
        ) : tab === "sources" ? (
          <Sources />
        ) : tab === "profile" ? (
          <ProfileScreen onInterestChanged={() => void interestChanged()} />
        ) : (
          <SettingsScreen onOpenSources={() => go("sources")} />
        )}
      </main>
    </div>
    </Frame>
  );
}
