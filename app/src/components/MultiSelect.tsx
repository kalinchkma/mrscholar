import { useId, useMemo, useState, type KeyboardEvent } from "react";
import { ChevronsUpDown, X } from "lucide-react";
import { addValue, buildRows, groupRows, removeLast, searchQuery, MAX_SEARCH_QUERY, removeValue, type MsOption } from "@/lib/multiselect";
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
  /** Called with the typed text (trimmed, capped) so the caller can search on the server; options then are not filtered locally. */
  onQuery?: (q: string) => void;
  /** Shows a searching hint while options are being fetched. */
  loading?: boolean;
};

export function MultiSelect({ label, options, value, onChange, allowCustom = false, placeholder, max, onQuery, loading = false }: MultiSelectProps) {
  const id = useId();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);

  const rows = useMemo(() => buildRows(options, query, value, allowCustom, onQuery !== undefined), [options, query, value, allowCustom, onQuery]);
  const full = max !== undefined && value.length >= max;
  const labelOf = (v: string) => options.find((o) => o.value === v)?.label ?? v;

  const groups = useMemo(() => groupRows(rows), [rows]);

  function changeQuery(q: string) {
    setQuery(q);
    onQuery?.(searchQuery(q));
  }

  function add(v: string) {
    const next = addValue(value, v, max);
    onChange(next);
    changeQuery("");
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
          if (!o) changeQuery("");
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
              onValueChange={changeQuery}
              maxLength={MAX_SEARCH_QUERY}
              onKeyDown={onKeyDown}
            />
            <CommandList>
              {loading && <p role="status" className="px-3 py-2 text-xs text-muted">Searching...</p>}
              {!loading && rows.length === 0 && <p className="py-6 text-center text-sm text-muted">No matches</p>}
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
