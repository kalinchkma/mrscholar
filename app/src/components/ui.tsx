import type { ButtonHTMLAttributes, ReactNode } from "react";
import { useId } from "react";
import { Button as ShButton } from "@/components/ui/button";
import { Badge as ShBadge } from "@/components/ui/badge";
import { Card as ShCard } from "@/components/ui/card";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

type Variant = "primary" | "secondary" | "danger" | "gold";
const VARIANT_MAP = {
  primary: "default",
  secondary: "outline",
  danger: "destructive",
  gold: "gold",
} as const;

export function Button({
  variant = "secondary",
  className,
  type = "button",
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return <ShButton type={type} variant={VARIANT_MAP[variant]} className={cn("min-h-9", className)} {...rest} />;
}

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <ShCard className={cn("gap-0 border-line p-4 shadow-sm", className)}>{children}</ShCard>;
}

export function PageTitle({ children, actions }: { children: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-center justify-between gap-2">
      <h1 className="text-2xl font-semibold tracking-tight">{children}</h1>
      {actions}
    </div>
  );
}

const BADGE_TONES = { plain: "secondary", good: "success", warn: "warning", bad: "danger", gold: "goldSoft" } as const;

export function Badge({ children, tone = "plain" }: { children: ReactNode; tone?: keyof typeof BADGE_TONES }) {
  return (
    <ShBadge variant={BADGE_TONES[tone]} className={tone === "plain" ? "border-line text-muted" : undefined}>
      {children}
    </ShBadge>
  );
}

export function Loading({ what = "Loading" }: { what?: string }) {
  return (
    <div role="status" className="flex flex-col gap-2 py-6">
      <span className="text-sm text-muted">{what}...</span>
      <Skeleton className="h-4 w-2/3" />
      <Skeleton className="h-4 w-1/2" />
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  return (
    <Alert variant="destructive">
      <AlertDescription className="gap-2">
        <p>Something went wrong: {error.message}</p>
        {onRetry && (
          <Button className="mt-1" onClick={onRetry}>
            Try again
          </Button>
        )}
      </AlertDescription>
    </Alert>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="rounded-lg border border-dashed border-line bg-surface-2/40 p-6 text-center text-sm text-muted">{children}</p>;
}

export function TextField({
  label,
  value,
  onChange,
  hint,
  type = "text",
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  hint?: string;
  type?: string;
  placeholder?: string;
}) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} type={type} className="min-h-9 border-border" value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} aria-describedby={hint ? `${id}-h` : undefined} />
      {hint && (
        <span id={`${id}-h`} className="text-xs text-muted">
          {hint}
        </span>
      )}
    </div>
  );
}

// Radix Select cannot use "" as an item value, so the "Any" choice travels as a sentinel.
const ANY = "__any__";

export function SelectField({
  label,
  value,
  onChange,
  options,
  any = "Any",
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
  any?: string | null;
}) {
  const id = useId();
  const known = value === "" ? any !== null : options.some((o) => o.value === value);
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Select value={value === "" ? (any !== null ? ANY : "") : value} onValueChange={(v) => onChange(v === ANY ? "" : v)}>
        <SelectTrigger id={id} className="min-h-9 w-full border-border">
          <SelectValue placeholder={known ? undefined : value || "Select..."} />
        </SelectTrigger>
        <SelectContent>
          {any !== null && <SelectItem value={ANY}>{any}</SelectItem>}
          {options.map((o) => (
            <SelectItem key={o.value} value={o.value}>
              {o.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

export function CheckField({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  const id = useId();
  return (
    <div className="flex min-h-9 items-center gap-2">
      <Checkbox id={id} checked={checked} onCheckedChange={(v) => onChange(v === true)} className="border-border" />
      <Label htmlFor={id} className="font-normal">
        {label}
      </Label>
    </div>
  );
}

/** Group of toggle checkboxes for picking several values. */
export function CheckGroup({
  legend,
  options,
  value,
  onChange,
}: {
  legend: string;
  options: { value: string; label: string }[];
  value: string[];
  onChange: (v: string[]) => void;
}) {
  return (
    <fieldset className="flex flex-col gap-1">
      <legend className="mb-1 text-sm font-medium">{legend}</legend>
      <div className="flex flex-wrap gap-x-4">
        {options.map((o) => (
          <CheckField
            key={o.value}
            label={o.label}
            checked={value.includes(o.value)}
            onChange={(on) => onChange(on ? [...value, o.value] : value.filter((v) => v !== o.value))}
          />
        ))}
      </div>
    </fieldset>
  );
}

export function Pager({ total, limit, offset, onChange }: { total: number; limit: number; offset: number; onChange: (offset: number) => void }) {
  if (total <= limit) return null;
  const page = Math.floor(offset / limit) + 1;
  const pages = Math.ceil(total / limit);
  return (
    <nav aria-label="Pagination" className="mt-4 flex items-center justify-center gap-3">
      <Button disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>
        Previous
      </Button>
      <span className="text-sm text-muted">
        Page {page} of {pages}
      </span>
      <Button disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>
        Next
      </Button>
    </nav>
  );
}
