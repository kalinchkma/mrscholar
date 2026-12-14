import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Opportunity } from "../../lib/types";
import { FundingSection, HowToApplySection, MatchSection, SourceSection, TimelineSection } from "./DetailSections";

const empty = {
  id: 1, title: "t", type: "scholarship", status: "active", verification: "verified", fields: [], degree_levels: [],
  funding_type: "unknown", amount_text: null, amount_value: null, amount_currency: null, intake: null, official_url: null,
  deadlines: [], documents: [], eligibility: {}, english_tests: null, how_to_apply: null, apply_url: null, duration: null,
  match: null, sources: [],
} as unknown as Opportunity;

const all = (o: Opportunity) =>
  [FundingSection, TimelineSection, HowToApplySection, MatchSection, SourceSection].map((C) => renderToStaticMarkup(<C o={o} />)).join("");

describe("detail sections", () => {
  it("hide when data is empty", () => {
    const html = all(empty);
    expect(html).toBe("");
    expect(html).not.toContain("null");
  });
  it("render data", () => {
    const o = {
      ...empty, amount_value: 1200, amount_currency: "EUR", funding_type: "full", intake: "Fall 2027", duration: "2 years",
      eligibility: { min_gpa: 3.2, nationalities: ["BD", "IN"], notes: null }, english_tests: { IELTS: 6.5 },
      how_to_apply: "Apply online", documents: ["CV", "Transcript"], apply_url: "https://example.org/apply",
      match: { score: 82, reasons: [{ label: "GPA ok", ok: true }, { label: "Age", ok: false }, { label: "Tests", ok: null }] },
      sources: [{ id: 1, name: "DAAD", url: null, found_url: null, last_checked: null, last_success: null }],
    } as Opportunity;
    const html = all(o);
    for (const t of ["Funding &amp; eligibility", "1,200 EUR", "BD, IN", "IELTS", "Fall 2027", "2 years", "Apply online", "Transcript", "https://example.org/apply", "82 / 100", "Not met", "Unknown", "DAAD"]) expect(html).toContain(t);
    expect(html).not.toContain("null");
  });
  it("does not link a javascript: apply url", () => {
    const html = renderToStaticMarkup(<HowToApplySection o={{ ...empty, apply_url: "javascript:alert(1)" }} />);
    expect(html).not.toContain("<a");
  });
});
