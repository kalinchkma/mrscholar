import type { Guide } from "../../lib/guides";
import type { Block } from "../../lib/markdown";

/** Number of tickable items in a list of blocks: checklist bullets and numbered steps. */
export function countTickable(blocks: Block[]): number {
  let n = 0;
  for (const b of blocks) {
    if (b.t === "ol") n += b.items.length;
    else if (b.t === "ul") n += b.items.filter((i) => i.checked !== null).length;
  }
  return n;
}

/** Sections with checklists or numbered steps are the "do this" part and start open; the rest is detail and starts folded. */
export function startsOpen(blocks: Block[]): boolean {
  return countTickable(blocks) > 0;
}

/** Short text for a section header: how many items it holds. */
export function sectionSummary(blocks: Block[]): string {
  const items = blocks.reduce((n, b) => n + (b.t === "ul" || b.t === "ol" ? b.items.length : 0), 0);
  if (items > 0) return `${items} ${items === 1 ? "item" : "items"}`;
  return "";
}

/** Searchable plain text of a guide: title, summary and body without markdown marks. */
function haystack(g: Guide): { title: string; rest: string } {
  const rest = `${g.summary}\n${g.body}`.replace(/[`*#>[\]()_-]+/g, " ").replace(/\s+/g, " ").toLowerCase();
  return { title: g.title.toLowerCase(), rest };
}

/** Guides that contain every word of the query; title matches come first. An empty query returns all guides unchanged. */
export function searchGuides(guides: Guide[], query: string): Guide[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length === 0) return guides;
  const scored = guides.flatMap((g) => {
    const h = haystack(g);
    const all = `${h.title} ${h.rest}`;
    if (!words.every((w) => all.includes(w))) return [];
    return [{ g, score: words.filter((w) => h.title.includes(w)).length }];
  });
  return scored.sort((a, b) => b.score - a.score).map((x) => x.g);
}
