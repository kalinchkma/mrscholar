import { useId, type ReactNode } from "react";
import { Info } from "lucide-react";
import { Checkbox } from "@/components/ui/checkbox";
import { SafeLink } from "../../components/SafeLink";
import type { Block, Inline } from "../../lib/markdown";
import { Note } from "../parts";

function inline(nodes: Inline[]): ReactNode[] {
  return nodes.map((n, i) => {
    switch (n.t) {
      case "text":
        return n.v;
      case "code":
        return <code key={i} className="rounded bg-surface-2 px-1 font-mono text-[0.9em]">{n.v}</code>;
      case "strong":
        return <strong key={i} className="font-semibold text-fg">{inline(n.c)}</strong>;
      case "em":
        return <em key={i}>{inline(n.c)}</em>;
      case "link":
        return <SafeLink key={i} href={n.href}>{inline(n.c)}</SafeLink>;
    }
  });
}

function CheckRow({ label, checked, onChange, num }: { label: ReactNode[]; checked: boolean; onChange: (v: boolean) => void; num?: number }) {
  const id = useId();
  return (
    <li className="list-none">
      <label htmlFor={id} className="flex cursor-pointer items-start gap-3 rounded-md border border-line bg-surface px-3 py-2.5 transition-colors hover:bg-surface-2 has-[:focus-visible]:border-ring">
        <Checkbox id={id} checked={checked} onCheckedChange={(v) => onChange(v === true)} className="mt-1" />
        {num !== undefined && <span aria-hidden="true" className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full bg-accent-soft font-mono text-xs font-medium text-accent">{num}</span>}
        <span className={checked ? "min-w-0 text-muted line-through" : "min-w-0 text-fg"}>{label}</span>
      </label>
    </li>
  );
}

/** Renders parsed markdown blocks in the editorial style. Checklist state is owned by the parent (in memory only). */
export function GuideBlocks({
  blocks,
  scope,
  isChecked,
  onToggle,
}: {
  blocks: Block[];
  scope: string;
  isChecked: (key: string, initial: boolean) => boolean;
  onToggle: (key: string, value: boolean) => void;
}) {
  return (
    <div className="flex max-w-[70ch] flex-col gap-4 text-base leading-7 text-fg">
      {blocks.map((b, i) => {
        switch (b.t) {
          case "heading":
            return <h4 key={i} className="mt-2 font-serif text-lg font-semibold">{inline(b.c)}</h4>;
          case "p":
            return <p key={i} className="max-w-prose">{inline(b.c)}</p>;
          case "quote":
            return <Note key={i} icon={Info}>{inline(b.c)}</Note>;
          case "ol":
            // Numbered steps are tickable, so a guide doubles as a to-do list.
            return (
              <ol key={i} aria-label="Steps" className="flex flex-col gap-2">
                {b.items.map((it, j) => {
                  const key = `${scope}:${i}:${j}`;
                  return <CheckRow key={j} num={j + 1} label={inline(it)} checked={isChecked(key, false)} onChange={(v) => onToggle(key, v)} />;
                })}
              </ol>
            );
          case "ul": {
            const checklist = b.items.some((it) => it.checked !== null);
            if (checklist) {
              return (
                <ul key={i} className="flex flex-col gap-2">
                  {b.items.map((it, j) => {
                    const key = `${scope}:${i}:${j}`;
                    return <CheckRow key={j} label={inline(it.c)} checked={isChecked(key, it.checked === true)} onChange={(v) => onToggle(key, v)} />;
                  })}
                </ul>
              );
            }
            return (
              <ul key={i} className="flex max-w-prose list-disc flex-col gap-1.5 pl-5 marker:text-muted">
                {b.items.map((it, j) => <li key={j}>{inline(it.c)}</li>)}
              </ul>
            );
          }
        }
      })}
    </div>
  );
}
