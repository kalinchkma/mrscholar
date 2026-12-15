import { act, type ReactElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Source } from "../lib/advisor";
import { Markdown } from "./Markdown";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const SOURCES: Source[] = [
  { kind: "opportunity", id: 12, title: "Chevening", subtitle: "UK", url: "https://chevening.org" },
  { kind: "professor", id: 3, title: "Ada Lovelace", subtitle: null, url: null },
  { kind: "paper", id: 5, title: "A paper", subtitle: "2024", url: null },
];

const html = (src: string, sources?: Source[]) => renderToStaticMarkup(<Markdown source={src} sources={sources} />);

describe("Markdown blocks", () => {
  it("renders headings one level down by default", () => {
    const out = html("# One\n\n## Two\n\n### Three");
    expect(out).toContain("<h2");
    expect(out).toContain("<h3");
    expect(out).toContain("<h4");
    expect(out).toContain("One");
  });
  it("renders unordered and ordered lists", () => {
    const out = html("- a\n* b\n\n1. first\n2. second");
    expect(out.match(/<ul/g)).toHaveLength(1);
    expect(out.match(/<ol/g)).toHaveLength(1);
    expect(out.match(/<li/g)).toHaveLength(4);
  });
  it("renders paragraphs and quotes", () => {
    const out = html("Hello\nworld\n\n> quoted");
    expect(out).toContain("<p");
    expect(out).toContain("Hello world");
    expect(out).toContain("<blockquote");
  });
  it("renders a table as plain text without crashing", () => {
    const out = html("| a | b |\n|---|---|\n| 1 | 2 |");
    expect(out).not.toContain("<table");
    expect(out).toContain("| 1 | 2 |");
  });
});

describe("Markdown inline", () => {
  it("renders bold, italic and code", () => {
    const out = html("**b** and *i* and `c`");
    expect(out).toContain("<strong>b</strong>");
    expect(out).toContain("<em>i</em>");
    expect(out).toContain(">c</code>");
  });
  it("links only https URLs", () => {
    const out = html("[ok](https://example.org/x)");
    expect(out).toContain('href="https://example.org/x"');
    expect(out).toContain('rel="noopener noreferrer"');
  });
  it("does not link javascript:, data: or file: URLs", () => {
    for (const bad of ["http://example.org", "javascript:alert(1)", "data:text/html,x", "file:///etc/passwd", "vbscript:x"]) {
      const out = html(`[click](${bad})`);
      expect(out).not.toContain("<a");
      expect(out).not.toContain("href");
      expect(out).toContain("click");
    }
  });
});

describe("Markdown safety and tags", () => {
  let root: Root | undefined;
  let host: HTMLElement | undefined;
  afterEach(() => {
    if (root) act(() => root!.unmount());
    host?.remove();
    root = undefined;
  });
  function mount(el: ReactElement) {
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    act(() => root!.render(el));
    return host;
  }

  it("shows <script> and <img> as text", () => {
    const h = mount(<Markdown source={'<script>alert(1)</script> <img src=x onerror="alert(1)">'} />);
    expect(h.querySelector("script")).toBeNull();
    expect(h.querySelector("img")).toBeNull();
    expect(h.textContent).toContain("<script>alert(1)</script>");
  });
  it("escapes markup in static output too", () => {
    expect(html("<script>x</script>")).toContain("&lt;script&gt;");
  });
  it("keeps tags as plain text without sources", () => {
    const out = html("See [O12] and [P3].");
    expect(out).toContain("[O12]");
    expect(out).toContain("[P3]");
  });
  it("turns matching tags into chips and leaves unknown ones as text", () => {
    const h = mount(<Markdown source="See [O12], [P3], [R5] and [O99]." sources={SOURCES} />);
    expect(h.textContent).toContain("O12");
    expect(h.textContent).not.toContain("[O12]");
    expect(h.textContent).toContain("[O99]");
    expect(h.querySelector('a[href="https://chevening.org/"]')).not.toBeNull();
    expect(h.querySelectorAll("span[title]")).toHaveLength(2);
  });
  it("matches by kind and id, not only the number", () => {
    const h = mount(<Markdown source="[P12] and [O3]" sources={SOURCES} />);
    expect(h.textContent).toContain("[P12]");
    expect(h.textContent).toContain("[O3]");
  });
  it("makes chips buttons that open the source in the app", () => {
    const onOpen = vi.fn();
    const h = mount(<Markdown source="Apply to **[O12]** now" sources={SOURCES} onOpenSource={onOpen} />);
    const b = h.querySelector("button")!;
    expect(b.getAttribute("aria-label")).toBe("Open source: Chevening");
    act(() => b.click());
    expect(onOpen).toHaveBeenCalledWith(SOURCES[0]);
    expect(h.querySelector("strong button")).not.toBeNull();
  });
  it("does not link a non-https source url", () => {
    const bad: Source[] = [{ kind: "opportunity", id: 1, title: "X", subtitle: null, url: "javascript:alert(1)" }];
    const h = mount(<Markdown source="[O1]" sources={bad} />);
    expect(h.querySelector("a")).toBeNull();
    expect(h.textContent).toContain("O1");
  });
});
