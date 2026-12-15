import { Building2, Check, CircleHelp, GraduationCap, Link2, Sparkles, Target, X } from "lucide-react";
import { SafeLink } from "../../components/SafeLink";
import { useApiQuery } from "../../lib/hooks";
import { formatDateTime } from "../../lib/format";
import type { Opportunity, Professor } from "../../lib/types";
import { NotStated, Section } from "./Section";

export function WhyMatch({ o }: { o: Opportunity }) {
  const m = o.match;
  if (!m) return null;
  return (
    <Section title="Why it matches you" icon={Target}>
      <p className="mb-2 text-lg font-semibold">{Math.round(m.score)} / 100</p>
      {m.reasons.length === 0 ? (
        <NotStated>No reasons recorded.</NotStated>
      ) : (
        <ul className="space-y-1.5">
          {m.reasons.map((r, i) => (
            <li key={i} className="flex items-start gap-2">
              {r.ok === true ? <Check className="mt-0.5 size-4 shrink-0 text-success" role="img" aria-label="Met" />
                : r.ok === false ? <X className="mt-0.5 size-4 shrink-0 text-danger" role="img" aria-label="Not met" />
                  : <CircleHelp className="mt-0.5 size-4 shrink-0 text-muted" role="img" aria-label="Unknown" />}
              <span className="break-words">{r.label}</span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

export function SourceCard({ o }: { o: Opportunity }) {
  const srcs = o.sources ?? [];
  if (!srcs.length && !o.official_url) return null;
  return (
    <Section title="Source" icon={Link2}>
      <ul className="space-y-2">
        {srcs.map((s) => (
          <li key={s.id} className="break-words">
            <span className="font-medium">{s.name}</span>
            {s.last_checked && <span className="block text-xs text-muted">Last checked {formatDateTime(s.last_checked)}</span>}
          </li>
        ))}
      </ul>
      {o.official_url && <p className={srcs.length ? "mt-2" : ""}><SafeLink href={o.official_url}>Open the source page</SafeLink></p>}
    </Section>
  );
}

export function UniversityCard({ o }: { o: Opportunity }) {
  const u = o.university;
  if (!u) return null;
  const place = [u.city, u.country].filter(Boolean).join(", ");
  return (
    <Section title="Host university" icon={Building2}>
      <p className="font-medium break-words">{u.name}</p>
      {place && <p className="text-muted">{place}</p>}
      {u.tier_overall && <p className="text-muted">Tier: {u.tier_overall}</p>}
      {u.website && <p><SafeLink href={u.website}>Website</SafeLink></p>}
    </Section>
  );
}

function SimilarCard({ items, onOpen }: { items: Opportunity[]; onOpen?: (id: number) => void }) {
  if (!items.length) return null;
  return (
    <Section title="Similar opportunities" icon={Sparkles}>
      <ul className="space-y-2">
        {items.map((s) => (
          <li key={s.id}>
            <button type="button" className="rounded-sm text-left text-accent underline underline-offset-2 outline-none break-words focus-visible:ring-[3px] focus-visible:ring-ring/50" onClick={() => onOpen?.(s.id)}>{s.title}</button>
            {s.university_name && <span className="block text-xs text-muted">{s.university_name}</span>}
          </li>
        ))}
      </ul>
    </Section>
  );
}

function ProfessorsCard({ items }: { items: Professor[] }) {
  if (!items.length) return null;
  return (
    <Section title="Professors at this university" icon={GraduationCap}>
      <ul className="space-y-1">
        {items.map((p) => (
          <li key={p.id} className="break-words">
            {p.name}
            {[p.position, p.department].filter(Boolean).length > 0 && <span className="text-muted"> - {[p.position, p.department].filter(Boolean).join(", ")}</span>}
          </li>
        ))}
      </ul>
    </Section>
  );
}

const arr = <T,>(d: T[] | { items: T[] } | null | undefined): T[] => (Array.isArray(d) ? d : (d?.items ?? []));

/** Sticky side column on wide screens. */
export function SideColumn({ o, onOpen }: { o: Opportunity; onOpen?: (id: number) => void }) {
  const similar = useApiQuery<Opportunity[] | { items: Opportunity[] }>(`/opportunities/${o.id}/similar?limit=6`);
  const profs = useApiQuery<Professor[] | { items: Professor[] }>(o.university ? `/opportunities/${o.id}/professors?limit=6` : null);
  return (
    <aside aria-label="Match, source and related" className="flex flex-col gap-4 lg:sticky lg:top-4 lg:max-h-[calc(100vh-2rem)] lg:self-start lg:overflow-y-auto lg:p-1">
      <WhyMatch o={o} />
      <SourceCard o={o} />
      <UniversityCard o={o} />
      <SimilarCard items={arr(similar.data)} onOpen={onOpen} />
      <ProfessorsCard items={arr(profs.data)} />
    </aside>
  );
}
