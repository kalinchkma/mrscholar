import type { Block } from "./markdown";

export interface GuideSection {
  id: string;
  /** Plain text of the heading, used for the table of contents. */
  title: string;
  blocks: Block[];
}

export interface SplitGuide {
  intro: Block[];
  sections: GuideSection[];
}

function plain(nodes: Extract<Block, { t: "heading" }>["c"]): string {
  return nodes.map((n) => (n.t === "text" || n.t === "code" ? n.v : plain(n.c))).join("");
}

/** Split parsed markdown into an intro and one section per "##" heading. The "#" title is dropped (the page shows it). */
export function splitSections(blocks: Block[], prefix = "s"): SplitGuide {
  const intro: Block[] = [];
  const sections: GuideSection[] = [];
  for (const b of blocks) {
    if (b.t === "heading" && b.level === 1) continue;
    if (b.t === "heading" && b.level === 2) {
      sections.push({ id: `${prefix}-${sections.length + 1}`, title: plain(b.c), blocks: [] });
    } else if (sections.length) sections[sections.length - 1].blocks.push(b);
    else intro.push(b);
  }
  return { intro, sections };
}

/** Number of checklist items (total) in a list of blocks. */
export function countChecklist(blocks: Block[]): number {
  let n = 0;
  for (const b of blocks) if (b.t === "ul") n += b.items.filter((i) => i.checked !== null).length;
  return n;
}

/** Zero-padded step number: 1 -> "01". */
export function stepNumber(i: number): string {
  return String(i + 1).padStart(2, "0");
}

/** Pick the active section id: the last one whose top has passed the offset line. */
export function pickActive(tops: { id: string; top: number }[], offset: number): string | null {
  let active: string | null = tops[0]?.id ?? null;
  for (const t of tops) if (t.top <= offset) active = t.id;
  return active;
}
