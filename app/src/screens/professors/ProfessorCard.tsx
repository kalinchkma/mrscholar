import { Building2, ChevronRight, Globe, Link2, Mail, MapPin, UserCheck } from "lucide-react";
import { ACCEPTING_LABEL } from "../../lib/professors";
import { countryName, safeContacts, type ProfessorFull } from "../../lib/professorDirectory";
import { Badge, Card } from "../../components/ui";
import { MetaItem } from "../parts";

const MAX_CHIPS = 5;

/** Icons for the contact routes a professor has (only safe ones count). */
function ContactBadges({ p }: { p: ProfessorFull }) {
  const kinds = new Set(safeContacts(p.contact).map((c) => c.kind));
  const items = [
    { kind: "email", text: "Email", Icon: Mail },
    { kind: "homepage", text: "Website", Icon: Globe },
    { kind: "orcid", text: "ORCID", Icon: Link2 },
  ].filter((i) => kinds.has(i.kind) || (i.kind === "homepage" && kinds.has("lab")));
  if (!p.has_contact && items.length === 0) return <span className="text-xs text-muted">No contact found yet</span>;
  return (
    <ul className="flex flex-wrap items-center gap-2" aria-label="Contact routes">
      <li className="flex items-center gap-1 text-xs font-medium text-success"><UserCheck className="size-3.5" aria-hidden="true" />Has contact</li>
      {items.map(({ kind, text, Icon }) => (
        <li key={kind} className="flex items-center gap-1 rounded-full border border-line bg-surface-2 px-2 py-0.5 text-xs text-fg"><Icon className="size-3" aria-hidden="true" />{text}</li>
      ))}
    </ul>
  );
}

/** One professor in the list: name, role, university and country, topics, metrics and contact badges. */
export function ProfessorCard({ p, university, onOpen }: { p: ProfessorFull; university?: string; onOpen: (id: number) => void }) {
  const role = [p.position, p.department].filter(Boolean).join(" - ");
  const place = [university, countryName(p.country_code)].filter(Boolean).join(", ");
  const chips = (p.keywords.length ? p.keywords : p.topics).slice(0, MAX_CHIPS);
  const acc = ACCEPTING_LABEL[p.accepting_status];
  return (
    <li className="list-none">
      <Card className="h-full gap-3 transition-colors hover:border-accent">
        <button type="button" onClick={() => onOpen(p.id)} className="group flex w-full items-start justify-between gap-2 rounded-sm text-left outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50">
          <span className="min-w-0">
            <span className="block text-base font-semibold break-words group-hover:underline">{p.name}</span>
            {role && <span className="mt-0.5 block text-sm text-muted break-words">{role}</span>}
            {place && <span className="mt-1 flex"><MetaItem icon={university ? Building2 : MapPin}>{place}</MetaItem></span>}
          </span>
          <ChevronRight className="mt-1 size-4 shrink-0 text-muted" aria-hidden="true" />
        </button>
        {chips.length > 0 && (
          <ul className="flex flex-wrap gap-1.5" aria-label="Topics">
            {chips.map((c) => <li key={c}><Badge>{c}</Badge></li>)}
          </ul>
        )}
        <dl className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
          <div className="flex gap-1"><dt className="text-muted">h-index</dt><dd className="font-medium tabular-nums">{p.h_index ?? "-"}</dd></div>
          <div className="flex gap-1"><dt className="text-muted">Citations</dt><dd className="font-medium tabular-nums">{p.citations != null ? p.citations.toLocaleString() : "-"}</dd></div>
          <div className="flex gap-1"><dt className="text-muted">Works</dt><dd className="font-medium tabular-nums">{p.works_count != null ? p.works_count.toLocaleString() : "-"}</dd></div>
          {p.accepting_status !== "unknown" && <Badge tone={acc.tone}>{acc.text}</Badge>}
        </dl>
        <ContactBadges p={p} />
      </Card>
    </li>
  );
}
