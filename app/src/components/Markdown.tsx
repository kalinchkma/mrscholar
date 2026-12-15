import type { ReactNode } from "react";
import type { Source, SourceKind } from "../lib/advisor";
import { parseMarkdown, type Block, type Inline } from "../lib/markdown";
import { safeHttpUrl } from "../lib/safeLink";
import { SafeLink } from "./SafeLink";

/** Optional source tags: "[O12]" (opportunity), "[P3]" (professor), "[R5]" (paper). */
export interface TagContext {
  sources: readonly Source[];
  onOpenSource?: (s: Source) => void;
}

const TAG_KIND: Record<string, SourceKind> = { O: "opportunity", P: "professor", R: "paper" };
const TAG = /\[([OPR])(\d{1,9})\]/g;
const CHIP = "mx-0.5 inline-flex items-center rounded-full border border-line bg-accent-soft px-1.5 align-baseline text-xs font-medium text-fg";

function TagChip({ source, tag, onOpen }: { source: Source; tag: string; onOpen?: (s: Source) => void }) {
  const label = `${tag.slice(1, -1)}`;
  if (onOpen)
    return (
      <button type="button" title={source.title} aria-label={`Open source: ${source.title}`} onClick={() => onOpen(source)} className={`${CHIP} cursor-pointer hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none`}>
        {label}
      </button>
    );
  if (safeHttpUrl(source.url))
    return (
      <SafeLink href={source.url} className={`${CHIP} no-underline`}>
        {label}
      </SafeLink>
    );
  return (
    <span title={source.title} className={CHIP}>
      {label}
    </span>
  );
}

/** Text with matching source tags replaced by chips; unknown tags stay as plain text. */
function withTags(text: string, ctx: TagContext | undefined, key: number): ReactNode {
  if (!ctx || ctx.sources.length === 0) return text;
  const out: ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(TAG)) {
    const src = ctx.sources.find((s) => s.kind === TAG_KIND[m[1]] && s.id === Number(m[2]));
    if (!src) continue;
    if (m.index > last) out.push(text.slice(last, m.index));
    out.push(<TagChip key={`${key}-${m.index}`} source={src} tag={m[0]} onOpen={ctx.onOpenSource} />);
    last = m.index + m[0].length;
  }
  if (out.length === 0) return text;
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function inline(nodes: Inline[], ctx?: TagContext): ReactNode[] {
  return nodes.map((n, i) => {
    switch (n.t) {
      case "text":
        return ctx ? <span key={i} className="contents">{withTags(n.v, ctx, i)}</span> : n.v;
      case "code":
        return (
          <code key={i} className="rounded bg-surface-2 px-1 text-sm">
            {n.v}
          </code>
        );
      case "strong":
        return <strong key={i}>{inline(n.c, ctx)}</strong>;
      case "em":
        return <em key={i}>{inline(n.c, ctx)}</em>;
      case "link":
        // Markdown links must be https; http and every other scheme render as plain text.
        if (!/^https:\/\//i.test(n.href.trim())) return <span key={i}>{inline(n.c)}</span>;
        return (
          <SafeLink key={i} href={n.href}>
            {inline(n.c)}
          </SafeLink>
        );
    }
  });
}

function block(b: Block, i: number, offset: number, ctx?: TagContext): ReactNode {
  switch (b.t) {
    case "heading": {
      // Page headings live outside; shift markdown headings down so the document outline stays sane.
      const level = Math.min(6, b.level + offset);
      const Tag = `h${level}` as "h2";
      return (
        <Tag key={i} className="mt-4 mb-2 font-semibold">
          {inline(b.c, ctx)}
        </Tag>
      );
    }
    case "p":
      return (
        <p key={i} className="my-2">
          {inline(b.c, ctx)}
        </p>
      );
    case "quote":
      return (
        <blockquote key={i} className="my-2 border-l-4 border-line pl-3 text-muted">
          {inline(b.c, ctx)}
        </blockquote>
      );
    case "ul":
      return (
        <ul key={i} className="my-2 list-disc space-y-1 pl-6">
          {b.items.map((it, j) => (
            <li key={j} className={it.checked === null ? "" : "list-none -ml-6"}>
              {it.checked !== null && (
                <span aria-label={it.checked ? "Done" : "To do"} role="img" className="mr-2">
                  {it.checked ? "☑" : "☐"}
                </span>
              )}
              {inline(it.c, ctx)}
            </li>
          ))}
        </ul>
      );
    case "ol":
      return (
        <ol key={i} className="my-2 list-decimal space-y-1 pl-6">
          {b.items.map((it, j) => (
            <li key={j}>{inline(it, ctx)}</li>
          ))}
        </ol>
      );
  }
}

/** Render markdown as React elements. headingOffset=1 turns "# x" into an h2. */
export function Markdown({
  source,
  headingOffset = 1,
  sources,
  onOpenSource,
  className = "max-w-prose",
}: {
  source: string;
  headingOffset?: number;
  /** Sources the text may cite with [O12] / [P3] / [R5] tags. */
  sources?: readonly Source[];
  onOpenSource?: (s: Source) => void;
  className?: string;
}) {
  const ctx = sources ? { sources, onOpenSource } : undefined;
  return <div className={`${className} leading-relaxed break-words`}>{parseMarkdown(source).map((b, i) => block(b, i, headingOffset, ctx))}</div>;
}
