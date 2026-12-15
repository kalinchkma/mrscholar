import { CalendarClock, Clock, Coins, Flag, GraduationCap, Wallet, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Fact, FactKey } from "./facts";

const ICONS: Record<FactKey, LucideIcon> = {
  deadline: CalendarClock,
  amount: Coins,
  funding: Wallet,
  level: GraduationCap,
  country: Flag,
  duration: Clock,
};

/** Strip of stat tiles. Renders nothing when there are no facts. */
export function KeyFacts({ facts }: { facts: Fact[] }) {
  if (!facts.length) return null;
  return (
    <dl aria-label="Key facts" className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
      {facts.map((f) => {
        const Icon = ICONS[f.key];
        return (
          <div
            key={f.key}
            data-fact={f.key}
            data-tone={f.tone ?? "plain"}
            className={cn("min-w-0 rounded-lg border bg-surface p-3", f.tone === "warn" ? "border-warn" : "border-line")}
          >
            <dt className="flex items-center gap-1.5 text-xs text-muted">
              <Icon className="size-3.5 shrink-0" aria-hidden="true" />
              {f.title}
            </dt>
            <dd className="mt-1 text-base font-semibold break-words">{f.value}</dd>
            {f.sub && <dd className={cn("text-xs", f.tone === "warn" ? "font-medium text-warn" : "text-muted")}>{f.sub}</dd>}
          </div>
        );
      })}
    </dl>
  );
}
