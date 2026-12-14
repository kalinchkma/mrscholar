import { describe, expect, it } from "vitest";
import { parseMarkdown } from "./markdown";
import { countChecklist, pickActive, splitSections, stepNumber } from "./guideToc";

const src = `# Title

Intro text.

## Checklist

- [ ] one
- [x] two

## Steps

1. a
2. b
`;

describe("guideToc", () => {
  it("splits at h2 and drops the h1", () => {
    const r = splitSections(parseMarkdown(src));
    expect(r.intro).toHaveLength(1);
    expect(r.sections.map((s) => s.title)).toEqual(["Checklist", "Steps"]);
    expect(r.sections.map((s) => s.id)).toEqual(["s-1", "s-2"]);
    expect(countChecklist(r.sections[0].blocks)).toBe(2);
    expect(countChecklist(r.sections[1].blocks)).toBe(0);
  });
  it("pads step numbers", () => {
    expect(stepNumber(0)).toBe("01");
    expect(stepNumber(11)).toBe("12");
  });
  it("picks the active section", () => {
    const tops = [{ id: "a", top: -200 }, { id: "b", top: 50 }, { id: "c", top: 600 }];
    expect(pickActive(tops, 100)).toBe("b");
    expect(pickActive([], 100)).toBeNull();
  });
});
