import { describe, expect, it } from "vitest";
import { addValue, buildRows, filterOptions, moveIndex, removeLast, removeValue, pickSingle, searchQuery, singleAsList, singleLabel } from "./multiselect";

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
  it("single pick replaces the current value and ignores blanks", () => {
    expect(pickSingle("cs", "bio")).toBe("bio");
    expect(pickSingle("cs", "  ")).toBe("cs");
    expect(pickSingle("", " law ")).toBe("law");
    expect(singleAsList("")).toEqual([]);
    expect(singleAsList("cs")).toEqual(["cs"]);
  });
  it("single label falls back to the raw value", () => {
    expect(singleLabel(OPTS, "cs")).toBe("Computer Science");
    expect(singleLabel(OPTS, "42")).toBe("42");
    expect(singleLabel(OPTS, "")).toBe("");
  });
  it("caps and trims the server query", () => {
    expect(searchQuery("  mit  ")).toBe("mit");
    expect(searchQuery("x".repeat(150))).toHaveLength(100);
  });
  it("skips local filtering for server-side search but still hides selected", () => {
    expect(buildRows(OPTS, "zzz", ["bio"], false, true).map((r) => (r.kind === "option" ? r.option.value : ""))).toEqual(["cs", "art"]);
  });
});
