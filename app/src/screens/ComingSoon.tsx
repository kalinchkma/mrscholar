import { Sparkles } from "lucide-react";
import { Badge } from "../components/ui";
import { Card } from "@/components/ui/card";
import { PageShell, PageHeader } from "./parts";

export function ComingSoon({ title, children }: { title: string; children: string }) {
  return (
    <PageShell>
      <PageHeader title={title} />
      <Card className="mx-auto w-full max-w-xl items-center gap-3 border-line px-6 py-10 text-center shadow-sm">
        <span className="flex size-12 items-center justify-center rounded-full bg-gold-soft text-gold">
          <Sparkles className="size-6" aria-hidden="true" />
        </span>
        <div><Badge tone="gold">Coming soon</Badge></div>
        <p className="max-w-md text-sm text-muted">{children}</p>
      </Card>
    </PageShell>
  );
}
