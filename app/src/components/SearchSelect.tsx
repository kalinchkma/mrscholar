import { useId, useMemo, useState } from "react";
import { Check, ChevronsUpDown, X } from "lucide-react";
import { buildRows, groupRows, MAX_SEARCH_QUERY, pickSingle, searchQuery, singleAsList, singleLabel, type MsOption } from "@/lib/multiselect";
import { Button } from "@/components/ui/button";
import { Command, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Label } from "@/components/ui/label";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

export type SearchSelectProps = {
  label: string;
  options: MsOption[];
  /** The chosen value, "" when nothing is chosen. */
  value: string;
  onChange: (v: string) => void;
  allowCustom?: boolean;
  placeholder?: string;
  /** A required choice cannot be cleared; optional ones get a clear button. */
  required?: boolean;
  /** Called with the typed text (trimmed, capped) for a server-side search; options then are not filtered locally. */
  onQuery?: (q: string) => void;
  loading?: boolean;
};

/** Searchable single choice: picking replaces the current value and closes the list. */
export function SearchSelect({ label, options, value, onChange, allowCustom = false, placeholder, required = false, onQuery, loading = false }: SearchSelectProps) {
  const id = useId();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);

  // The current value stays in the list (marked) so it can be seen and re-picked.
  const rows = useMemo(() => buildRows(options, query, [], allowCustom, onQuery !== undefined), [options, query, allowCustom, onQuery]);
  const groups = useMemo(() => groupRows(rows), [rows]);
  const current = singleLabel(options, value);

  function changeQuery(q: string) {
    setQuery(q);
    onQuery?.(searchQuery(q));
  }

  function pick(v: string) {
    onChange(pickSingle(value, v));
    changeQuery("");
    setOpen(false);
  }

  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={`${id}-in`}>{label}</Label>
      <div className="flex items-center gap-1.5">
        <Popover
          open={open}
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
              aria-expanded={open}
              aria-haspopup="listbox"
              className={`min-h-9 min-w-0 flex-1 justify-between border-border font-normal ${value ? "text-fg" : "text-muted"}`}
            >
              <span className="truncate">{value ? current : (placeholder ?? "Select...")}</span>
              <ChevronsUpDown className="size-4 shrink-0 opacity-60" aria-hidden />
            </Button>
          </PopoverTrigger>
          <PopoverContent className="w-(--radix-popover-trigger-width) min-w-56 p-0" align="start">
            <Command shouldFilter={false}>
              <CommandInput
                placeholder={allowCustom ? "Search or type to use..." : "Search..."}
                value={query}
                onValueChange={changeQuery}
                maxLength={MAX_SEARCH_QUERY}
              />
              <CommandList>
                {loading && <p role="status" className="px-3 py-2 text-xs text-muted">Searching...</p>}
                {!loading && rows.length === 0 && <p className="py-6 text-center text-sm text-muted">No matches</p>}
                {groups.map((g, gi) => (
                  <CommandGroup key={`${g.heading ?? ""}:${gi}`} heading={g.heading}>
                    {g.rows.map((r) => {
                      const v = r.kind === "option" ? r.option.value : r.value;
                      return (
                        <CommandItem key={r.kind === "option" ? v : `custom:${v}`} value={r.kind === "option" ? v : `custom:${v}`} onSelect={() => pick(v)}>
                          {r.kind === "option" ? r.option.label : `Use '${r.value}'`}
                          {r.kind === "option" && v === value && <Check className="ml-auto size-4" aria-label="Selected" />}
                        </CommandItem>
                      );
                    })}
                  </CommandGroup>
                ))}
              </CommandList>
            </Command>
          </PopoverContent>
        </Popover>
        {!required && singleAsList(value).length > 0 && (
          <Button type="button" variant="ghost" size="icon" aria-label={`Clear ${label}`} onClick={() => onChange("")}>
            <X className="size-4" aria-hidden />
          </Button>
        )}
      </div>
    </div>
  );
}
