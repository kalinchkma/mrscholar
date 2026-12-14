import { FUNDING_NEEDS, FUNDING_TYPES, OPPORTUNITY_TYPES, TIERS, VERIFICATIONS } from "./types";
import { label } from "./format";

const opts = (xs: readonly string[]) => xs.map((value) => ({ value, label: label(value) }));
export const TYPE_OPTIONS = opts(OPPORTUNITY_TYPES);
export const FUNDING_TYPE_OPTIONS = opts(FUNDING_TYPES);
export const TIER_OPTIONS = opts(TIERS);
export const VERIFICATION_OPTIONS = opts(VERIFICATIONS);
export const FUNDING_NEED_OPTIONS = [
  { value: FUNDING_NEEDS[0], label: "Fully funded only" },
  { value: FUNDING_NEEDS[1], label: "Partial funding is fine" },
  { value: FUNDING_NEEDS[2], label: "I can self-fund" },
];
export const FIELD_SUGGESTIONS = ["Computer science", "Medicine", "Robotics", "Engineering", "Physics", "Economics"];
