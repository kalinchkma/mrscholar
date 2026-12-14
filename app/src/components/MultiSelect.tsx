import { useId, useMemo, useState, type KeyboardEvent } from "react";
import { ChevronsUpDown, X } from "lucide-react";
import { addValue, buildRows, removeLast, removeValue, type MsOption } from "@/lib/multiselect";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Command, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Label } from "@/components/ui/label";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

export type MultiSelectProps = {
  label: string;
  options: MsOption[];
  value: string[];
  onChange: (v: string[]) => void;
  allowCustom?: boolean;
  placeholder?: string;
  max?: number;
};

export function MultiSelect({ label, options, value, onChange, allowCustom = false, placeholder, max }: MultiSelectProps) {
  const id = useId();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);

  const rows = useMemo(() => buildRows(options, query, value, allowCustom), [options, query, value, allowCustom]);
  const full = max !== undefined && value.length >= max;
  const labelOf = (v: string) => options.find((o) => o.value === v)?.label ?? v;

  // Consecutive rows that share a group heading go into one CommandGroup.
  const groups = useMemo(() => {
    const out: { heading?: string; rows: typeof rows }[] = [];
    for (const r of rows) {
      const heading = r.kind === "option" ? r.option.group : undefined;
      const last = out[out.length - 1];
      if (last && last.heading === heading) last.rows.push(r);
      else out.push({ heading, rows: [r] });
    }
    return out;
  }, [rows]);

  function add(v: string) {
    const next = addValue(value, v, max);
    onChange(next);
    setQuery("");
    if (max !== undefined && next.length >= max) setOpen(false);
  }

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Backspace" && query === "" && value.length > 0) onChange(removeLast(value));
  }

  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={`${id}-in`}>{label}</Label>
      {value.length > 0 && (
        <ul className="flex flex-wrap gap-1.5" aria-label={`${label}: selected`}>
          {value.map((v) => (
            <li key={v}>
              <Badge variant="secondary" className="gap-1 border-line py-0.5 pr-1 pl-2.5 text-fg">
                {labelOf(v)}
                <button
                  type="button"
                  aria-label={`Remove ${labelOf(v)}`}
                  className="inline-flex size-5 items-center justify-center rounded-full text-muted hover:bg-accent-soft hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                  onClick={() => onChange(removeValue(value, v))}
                >
                  <X className="size-3" aria-hidden />
                </button>
              </Badge>
            </li>
          ))}
        </ul>
      )}
      <Popover
        open={open && !full}
        onOpenChange={(o) => {
          setOpen(o);
          if (!o) setQuery("");
        }}
      >
        <PopoverTrigger asChild>
          <Button
            id={`${id}-in`}
            type="button"
            variant="outline"
            role="combobox"
            aria-expanded={open && !full}
            disabled={full}
            className="min-h-9 w-full justify-between border-border font-normal text-muted"
          >
            <span className="truncate">{full ? `Maximum ${max} selected` : (placeholder ?? "Select...")}</span>
            <ChevronsUpDown className="size-4 shrink-0 opacity-60" aria-hidden />
          </Button>
        </PopoverTrigger>
        <PopoverContent className="w-(--radix-popover-trigger-width) min-w-56 p-0" align="start">
          <Command shouldFilter={false}>
            <CommandInput
              placeholder={allowCustom ? "Search or type to add..." : "Search..."}
              value={query}
              onValueChange={setQuery}
              onKeyDown={onKeyDown}
            />
            <CommandList>
              {rows.length === 0 && <p className="py-6 text-center text-sm text-muted">No matches</p>}
              {groups.map((g, gi) => (
                <CommandGroup key={`${g.heading ?? ""}:${gi}`} heading={g.heading}>
                  {g.rows.map((r) => (
                    <CommandItem
                      key={r.kind === "option" ? r.option.value : `custom:${r.value}`}
                      value={r.kind === "option" ? r.option.value : `custom:${r.value}`}
                      onSelect={() => add(r.kind === "option" ? r.option.value : r.value)}
                    >
                      {r.kind === "option" ? r.option.label : `Add '${r.value}'`}
                    </CommandItem>
                  ))}
                </CommandGroup>
              ))}
            </CommandList>
          </Command>
        </PopoverContent>
      </Popover>
      {max !== undefined && (
        <span className="text-xs text-muted">
          {value.length} of {max} selected
        </span>
      )}
    </div>
  );
}
