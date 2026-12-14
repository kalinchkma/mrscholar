// A small, safe markdown parser for the built-in guides. It produces a tree; React renders it as
// elements (never as raw HTML), so text from content cannot inject markup.

export type Inline =
  | { t: "text"; v: string }
  | { t: "code"; v: string }
  | { t: "strong"; c: Inline[] }
  | { t: "em"; c: Inline[] }
  | { t: "link"; href: string; c: Inline[] };

export type Block =
  | { t: "heading"; level: number; c: Inline[] }
  | { t: "p"; c: Inline[] }
  | { t: "ul"; items: { checked: boolean | null; c: Inline[] }[] }
  | { t: "ol"; items: Inline[][] }
  | { t: "quote"; c: Inline[] };

const TOKEN = /(`[^`]+`|\*\*[^*]+\*\*|\*[^*\s][^*]*\*|\[[^\]]+\]\([^)\s]+\))/;

export function parseInline(src: string): Inline[] {
  const out: Inline[] = [];
  for (const part of src.split(TOKEN)) {
    if (!part) continue;
    if (part.startsWith("`") && part.endsWith("`") && part.length > 1) out.push({ t: "code", v: part.slice(1, -1) });
    else if (part.startsWith("**") && part.endsWith("**") && part.length > 4) out.push({ t: "strong", c: parseInline(part.slice(2, -2)) });
    else if (part.startsWith("*") && part.endsWith("*") && part.length > 2) out.push({ t: "em", c: parseInline(part.slice(1, -1)) });
    else {
      const m = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(part);
      if (m) out.push({ t: "link", href: m[2], c: parseInline(m[1]) });
      else out.push({ t: "text", v: part });
    }
  }
  return out;
}

export function parseMarkdown(src: string): Block[] {
  const blocks: Block[] = [];
  const lines = src.replace(/\r\n?/g, "\n").split("\n");
  let para: string[] = [];
  const flush = () => {
    if (para.length) blocks.push({ t: "p", c: parseInline(para.join(" ")) });
    para = [];
  };
  for (const raw of lines) {
    const line = raw.trimEnd();
    let m: RegExpExecArray | null;
    if (!line.trim()) {
      flush();
    } else if ((m = /^(#{1,6})\s+(.*)$/.exec(line))) {
      flush();
      blocks.push({ t: "heading", level: m[1].length, c: parseInline(m[2]) });
    } else if ((m = /^\s*[-*]\s+(?:\[( |x|X)\]\s+)?(.*)$/.exec(line))) {
      flush();
      const checked = m[1] === undefined ? null : m[1] !== " ";
      const last = blocks[blocks.length - 1];
      const item = { checked, c: parseInline(m[2]) };
      if (last && last.t === "ul") last.items.push(item);
      else blocks.push({ t: "ul", items: [item] });
    } else if ((m = /^\s*\d+[.)]\s+(.*)$/.exec(line))) {
      flush();
      const last = blocks[blocks.length - 1];
      if (last && last.t === "ol") last.items.push(parseInline(m[1]));
      else blocks.push({ t: "ol", items: [parseInline(m[1])] });
    } else if ((m = /^>\s?(.*)$/.exec(line))) {
      flush();
      blocks.push({ t: "quote", c: parseInline(m[1]) });
    } else {
      para.push(line.trim());
    }
  }
  flush();
  return blocks;
}

export interface FrontMatter {
  [key: string]: unknown;
}

/** Split "---\nkey: <json>\n---\nbody". Values that are not valid JSON are kept as plain strings. */
export function parseFrontMatter(src: string): { meta: FrontMatter; body: string } {
  const text = src.replace(/\r\n?/g, "\n");
  if (!text.startsWith("---\n")) return { meta: {}, body: text };
  const end = text.indexOf("\n---", 4);
  if (end === -1) return { meta: {}, body: text };
  const meta: FrontMatter = {};
  for (const line of text.slice(4, end).split("\n")) {
    const i = line.indexOf(":");
    if (i < 1) continue;
    const key = line.slice(0, i).trim();
    const val = line.slice(i + 1).trim();
    try {
      meta[key] = JSON.parse(val);
    } catch {
      meta[key] = val;
    }
  }
  return { meta, body: text.slice(end + 4).replace(/^\n+/, "") };
}
