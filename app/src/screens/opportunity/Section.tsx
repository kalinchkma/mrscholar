import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Card } from "../../components/ui";
import { cn } from "@/lib/utils";

/** Detail-page section: a card with a quiet, uppercase heading. */
export function Section({ title, icon: Icon, children, className }: { title: string; icon?: LucideIcon; children: ReactNode; className?: string }) {
  return (
    <Card className={cn("flex flex-col gap-3", className)}>
      <h2 className="flex items-center gap-2 border-b border-line pb-2 text-xs font-semibold tracking-wide text-muted uppercase">
        {Icon && <Icon className="size-4" aria-hidden="true" />}
        {title}
      </h2>
      <div className="text-sm">{children}</div>
    </Card>
  );
}

/** Compact hint for a missing field that matters. */
export function NotStated({ children }: { children: ReactNode }) {
  return <p className="text-sm text-muted">{children}</p>;
}
