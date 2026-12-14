import { MultiSelect } from "@/components/MultiSelect";
import type { MsOption } from "../../lib/multiselect";

/** Searchable single choice: "" means nothing chosen. */
export function SingleSelect({ label, options, value, onChange, placeholder, allowCustom }: {
  label: string;
  options: MsOption[];
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  allowCustom?: boolean;
}) {
  return <MultiSelect label={label} options={options} value={value ? [value] : []} onChange={(v) => onChange(v[v.length - 1] ?? "")} max={1} placeholder={placeholder} allowCustom={allowCustom} />;
}
