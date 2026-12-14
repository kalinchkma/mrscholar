import type { ReactNode } from "react";
import { parseMarkdown, type Block, type Inline } from "../lib/markdown";
import { SafeLink } from "./SafeLink";

function inline(nodes: Inline[]): ReactNode[] {
  return nodes.map((n, i) => {
    switch (n.t) {
      case "text":
        return n.v;
      case "code":
        return (
          <code key={i} className="rounded bg-surface-2 px-1 text-sm">
            {n.v}
          </code>
        );
      case "strong":
        return <strong key={i}>{inline(n.c)}</strong>;
      case "em":
        return <em key={i}>{inline(n.c)}</em>;
      case "link":
        return (
          <SafeLink key={i} href={n.href}>
            {inline(n.c)}
          </SafeLink>
        );
    }
  });
}

function block(b: Block, i: number, offset: number): ReactNode {
  switch (b.t) {
    case "heading": {
      // Page headings live outside; shift markdown headings down so the document outline stays sane.
      const level = Math.min(6, b.level + offset);
      const Tag = `h${level}` as "h2";
      return (
        <Tag key={i} className="mt-4 mb-2 font-semibold">
          {inline(b.c)}
        </Tag>
      );
    }
    case "p":
      return (
        <p key={i} className="my-2">
          {inline(b.c)}
        </p>
      );
    case "quote":
      return (
        <blockquote key={i} className="my-2 border-l-4 border-line pl-3 text-muted">
          {inline(b.c)}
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
              {inline(it.c)}
            </li>
          ))}
        </ul>
      );
    case "ol":
      return (
        <ol key={i} className="my-2 list-decimal space-y-1 pl-6">
          {b.items.map((it, j) => (
            <li key={j}>{inline(it)}</li>
          ))}
        </ol>
      );
  }
}

/** Render markdown as React elements. headingOffset=1 turns "# x" into an h2. */
export function Markdown({ source, headingOffset = 1 }: { source: string; headingOffset?: number }) {
  return <div className="max-w-prose leading-relaxed">{parseMarkdown(source).map((b, i) => block(b, i, headingOffset))}</div>;
}
