import { describe, expect, it } from "vitest";
import type { Guide } from "../../lib/guides";
import { parseMarkdown } from "../../lib/markdown";
import { countTickable, searchGuides, sectionSummary, startsOpen } from "./guideView";

const g = (id: string, title: string, summary: string, body = ""): Guide => ({ id, title, summary, body, stage: "", order: 0, estTime: "", kind: "guide", links: [] });
const guides = [
  g("a", "Plan your application", "Decide where to apply", "Make a **budget** for fees."),
  g("b", "Statement of purpose", "Write a strong SOP", "Mention the supervisor and your plan."),
];

describe("guideView", () => {
  it("counts checklist bullets and numbered steps, not plain bullets", () => {
    const blocks = parseMarkdown("- [ ] a\n- [x] b\n\n1. one\n2. two\n3. three\n\n- plain\n- plain");
    expect(countTickable(blocks)).toBe(5);
    expect(startsOpen(blocks)).toBe(true);
    expect(startsOpen(parseMarkdown("- plain\n- bullet"))).toBe(false);
    expect(sectionSummary(parseMarkdown("1. one\n2. two"))).toBe("2 items");
    expect(sectionSummary(parseMarkdown("Just text."))).toBe("");
  });

  it("searches title, summary and body; all words must match; title hits first", () => {
    expect(searchGuides(guides, "")).toBe(guides);
    expect(searchGuides(guides, "budget").map((x) => x.id)).toEqual(["a"]);
    expect(searchGuides(guides, "sop write").map((x) => x.id)).toEqual(["b"]);
    expect(searchGuides(guides, "plan").map((x) => x.id)).toEqual(["a", "b"]);
    expect(searchGuides(guides, "zebra")).toEqual([]);
  });
});
