import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Markdown } from "../components/Markdown";
import { STAGE_GUIDES } from "./guides";
import { parseFrontMatter } from "./markdown";

const sample = `---
id: "stage-x"
title: "Stage X: Test"
stage: "X"
order: 3
tags: ["a", "b"]
---

# Stage X: Test

## Checklist

- [ ] Find the **fee**
- [x] Done thing

## Steps

1. Read [official page](https://example.org/a).
2. Do not open [bad](javascript:alert(1)).

Plain <script>alert(1)</script> text.
`;

describe("front matter", () => {
  it("parses JSON values and returns the body", () => {
    const { meta, body } = parseFrontMatter(sample);
    expect(meta).toMatchObject({ id: "stage-x", stage: "X", order: 3, tags: ["a", "b"] });
    expect(body.startsWith("# Stage X: Test")).toBe(true);
  });
});

describe("Markdown rendering", () => {
  const html = renderToStaticMarkup(<Markdown source={parseFrontMatter(sample).body} />);
  it("renders headings, lists and checkboxes", () => {
    expect(html).toContain("<h2");
    expect(html).toContain("Checklist</h3>");
    expect(html).toContain("<ol");
    expect(html).toContain("<strong>fee</strong>");
    expect(html).toContain('aria-label="To do"');
    expect(html).toContain('aria-label="Done"');
  });
  it("links only http(s) and escapes raw HTML", () => {
    expect(html).toContain('href="https://example.org/a"');
    expect(html).not.toContain("javascript:");
    expect(html).not.toContain("<script");
    expect(html).toContain("&lt;script&gt;");
  });
});

describe("bundled guides", () => {
  it("loads stages A to K from content/ and renders one", () => {
    expect(STAGE_GUIDES.map((g) => g.stage)).toEqual(["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K"]);
    const f = STAGE_GUIDES.find((g) => g.stage === "F")!;
    const out = renderToStaticMarkup(<Markdown source={f.body} />);
    expect(out).toContain("fee waiver");
    expect(out).toContain("<ol");
    expect(out).not.toContain("---");
  });
});
