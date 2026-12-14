import { parseFrontMatter } from "./markdown";

// Guide content is bundled at build time from the repo's content/ folder. A backend content API comes later.
const files = import.meta.glob("../../../content/{guides,documents,research}/*.md", {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;

export interface Guide {
  id: string;
  title: string;
  stage: string;
  order: number;
  summary: string;
  estTime: string;
  kind: "guide" | "document" | "research";
  links: { label: string; url: string }[];
  body: string;
}

function build(): Guide[] {
  const out: Guide[] = [];
  for (const [path, raw] of Object.entries(files)) {
    const { meta, body } = parseFrontMatter(raw);
    const kind = path.includes("/documents/") ? "document" : path.includes("/research/") ? "research" : "guide";
    const links = Array.isArray(meta.official_links) ? (meta.official_links as { label: string; url: string }[]) : [];
    out.push({
      id: String(meta.id ?? path),
      title: String(meta.title ?? path),
      stage: String(meta.stage ?? ""),
      order: Number(meta.order ?? 0),
      summary: String(meta.summary ?? ""),
      estTime: String(meta.est_time ?? ""),
      kind,
      links,
      body,
    });
  }
  return out.sort((a, b) => a.kind.localeCompare(b.kind) || a.order - b.order || a.id.localeCompare(b.id));
}

export const ALL_GUIDES: Guide[] = build();
/** The process guides, stages A to K, in order. */
export const STAGE_GUIDES: Guide[] = ALL_GUIDES.filter((g) => g.kind === "guide").sort((a, b) => a.stage.localeCompare(b.stage));
