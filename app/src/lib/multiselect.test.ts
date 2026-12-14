import { describe, expect, it } from "vitest";
import { addValue, buildRows, filterOptions, moveIndex, removeLast, removeValue } from "./multiselect";

const OPTS = [
  { value: "cs", label: "Computer Science", group: "STEM" },
  { value: "bio", label: "Biology", group: "STEM" },
  { value: "art", label: "Art History", group: "Arts" },
];

describe("multiselect", () => {
  it("filters case-insensitively and hides selected", () => {
    expect(filterOptions(OPTS, "SCI", []).map((o) => o.value)).toEqual(["cs"]);
    expect(filterOptions(OPTS, "", ["bio"]).map((o) => o.value)).toEqual(["cs", "art"]);
  });
  it("offers a custom row only without an exact match", () => {
    expect(buildRows(OPTS, "biology", [], true).some((r) => r.kind === "custom")).toBe(false);
    expect(buildRows(OPTS, "Law", [], true)).toEqual([{ kind: "custom", value: "Law" }]);
    expect(buildRows(OPTS, "Law", [], false)).toEqual([]);
    expect(buildRows(OPTS, "Law", ["law"], true)).toEqual([]);
  });
  it("adds with dedupe, trim and max", () => {
    expect(addValue(["a"], " b ")).toEqual(["a", "b"]);
    const same = ["a"];
    expect(addValue(same, "a")).toBe(same);
    expect(addValue(same, "  ")).toBe(same);
    expect(addValue(same, "b", 1)).toBe(same);
  });
  it("removes values", () => {
    expect(removeValue(["a", "b"], "a")).toEqual(["b"]);
    expect(removeLast(["a", "b"])).toEqual(["a"]);
    expect(removeLast([])).toEqual([]);
  });
  it("moves the highlight with wrap", () => {
    expect(moveIndex(-1, 1, 3)).toBe(0);
    expect(moveIndex(-1, -1, 3)).toBe(2);
    expect(moveIndex(2, 1, 3)).toBe(0);
    expect(moveIndex(0, -1, 3)).toBe(2);
    expect(moveIndex(0, 1, 0)).toBe(-1);
  });
});
