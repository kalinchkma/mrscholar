import { Building2, GraduationCap, Sparkles } from "lucide-react";
import { SafeLink } from "../../components/SafeLink";
import { useApiQuery } from "../../lib/hooks";
import type { Opportunity, Professor } from "../../lib/types";
import { SectionCard } from "../parts";

export function UniversityBox({ o }: { o: Opportunity }) {
  const u = o.university;
  if (!u) return null;
  const place = [u.city, u.country].filter(Boolean).join(", ");
  return (
    <SectionCard title="Host university" icon={Building2}>
      <p className="font-medium break-words">{u.name}</p>
      {place && <p className="text-sm text-muted">{place}</p>}
      {u.tier_overall && <p className="text-sm text-muted">Tier: {u.tier_overall}</p>}
      {u.website && <p className="text-sm"><SafeLink href={u.website}>Website</SafeLink></p>}
    </SectionCard>
  );
}

export function SimilarList({ items, onOpen }: { items: Opportunity[]; onOpen?: (id: number) => void }) {
  if (!items.length) return null;
  return (
    <SectionCard title="Similar opportunities" icon={Sparkles}>
      <ul className="space-y-1 text-sm">
        {items.map((s) => (
          <li key={s.id}>
            <button type="button" className="text-left text-accent underline underline-offset-2 break-words" onClick={() => onOpen?.(s.id)}>{s.title}</button>
            {s.university_name && <span className="text-muted"> - {s.university_name}</span>}
          </li>
        ))}
      </ul>
    </SectionCard>
  );
}

export function ProfessorList({ items }: { items: Professor[] }) {
  if (!items.length) return null;
  return (
    <SectionCard title="Professors at this university" icon={GraduationCap}>
      <ul className="space-y-1 text-sm">
        {items.map((p) => (
          <li key={p.id} className="break-words">
            {p.name}
            {[p.position, p.department].filter(Boolean).length > 0 && <span className="text-muted"> - {[p.position, p.department].filter(Boolean).join(", ")}</span>}
          </li>
        ))}
      </ul>
    </SectionCard>
  );
}

export function RelatedSections({ o, onOpen }: { o: Opportunity; onOpen?: (id: number) => void }) {
  const similar = useApiQuery<Opportunity[] | { items: Opportunity[] }>(`/opportunities/${o.id}/similar?limit=6`);
  const profs = useApiQuery<Professor[] | { items: Professor[] }>(o.university ? `/opportunities/${o.id}/professors?limit=6` : null);
  const arr = <T,>(d: T[] | { items: T[] } | null | undefined): T[] => (Array.isArray(d) ? d : (d?.items ?? []));
  return (
    <>
      <UniversityBox o={o} />
      <SimilarList items={arr(similar.data)} onOpen={onOpen} />
      <ProfessorList items={arr(profs.data)} />
    </>
  );
}
