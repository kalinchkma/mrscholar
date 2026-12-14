import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Opportunity, Professor } from "../../lib/types";
import { ProfessorList, SimilarList, UniversityBox } from "./RelatedSections";

describe("related sections", () => {
  it("hide when empty", () => {
    expect(renderToStaticMarkup(<SimilarList items={[]} />)).toBe("");
    expect(renderToStaticMarkup(<ProfessorList items={[]} />)).toBe("");
    expect(renderToStaticMarkup(<UniversityBox o={{ university: null } as Opportunity} />)).toBe("");
  });
  it("render data without null", () => {
    const html =
      renderToStaticMarkup(<SimilarList items={[{ id: 2, title: "Alt grant", university_name: null } as Opportunity]} />) +
      renderToStaticMarkup(<ProfessorList items={[{ id: 1, name: "Ada", position: null, department: "CS" } as Professor]} />) +
      renderToStaticMarkup(<UniversityBox o={{ university: { id: 1, name: "TU Berlin", country: "DE", city: null, website: "javascript:x", tier_overall: null } } as Opportunity} />);
    expect(html).toContain("Alt grant");
    expect(html).toContain("Ada");
    expect(html).toContain("TU Berlin");
    expect(html).not.toContain("null");
    expect(html).not.toContain("<a ");
  });
});
