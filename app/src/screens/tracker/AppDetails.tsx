import { useId, useState } from "react";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { formatDate } from "../../lib/format";
import type { Application } from "../../lib/types";
import { Button, TextField } from "../../components/ui";

export type AppPatch = Partial<Pick<Application, "stage" | "notes" | "steps" | "documents">>;

/** Expanded part of a tracked application: steps, documents and notes, saved through `patch`. */
export function AppDetails({ app, patch }: { app: Application; patch: (body: AppPatch) => Promise<void> }) {
  const [newStep, setNewStep] = useState("");
  const [notes, setNotes] = useState(app.notes ?? "");
  const uid = useId();
  return (
    <div className="grid gap-4 border-t border-line pt-3 md:grid-cols-2">
      <fieldset>
        <legend className="mb-1 text-xs font-medium text-muted">Steps</legend>
        <ul className="space-y-1">
          {app.steps.map((s, i) => (
            <li key={i} className="flex items-center gap-2">
              <Checkbox id={`${uid}-s${i}`} className="border-border" checked={s.done} onCheckedChange={(v) => void patch({ steps: app.steps.map((x, j) => (j === i ? { ...x, done: v === true } : x)) })} />
              <Label htmlFor={`${uid}-s${i}`} className={s.done ? "font-normal text-muted line-through" : "font-normal"}>{s.title}{s.due ? ` (${formatDate(s.due)})` : ""}</Label>
            </li>
          ))}
        </ul>
        <form
          className="mt-2 flex items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (!newStep.trim()) return;
            void patch({ steps: [...app.steps, { title: newStep.trim(), done: false, due: null }] });
            setNewStep("");
          }}
        >
          <div className="flex-1"><TextField label="Add a step" value={newStep} onChange={setNewStep} /></div>
          <Button type="submit" disabled={!newStep.trim()}>Add</Button>
        </form>
      </fieldset>
      <div className="flex flex-col gap-3">
        {app.documents.length > 0 && (
          <fieldset>
            <legend className="mb-1 text-xs font-medium text-muted">Documents</legend>
            <ul className="space-y-1">
              {app.documents.map((d, i) => (
                <li key={i} className="flex items-center gap-2">
                  <Checkbox id={`${uid}-d${i}`} className="border-border" checked={d.done} onCheckedChange={(v) => void patch({ documents: app.documents.map((x, j) => (j === i ? { ...x, done: v === true } : x)) })} />
                  <Label htmlFor={`${uid}-d${i}`} className="font-normal">{d.name}</Label>
                </li>
              ))}
            </ul>
          </fieldset>
        )}
        <div>
          <TextField label="Notes" value={notes} onChange={setNotes} />
          {notes !== (app.notes ?? "") && <Button className="mt-2" onClick={() => void patch({ notes })}>Save notes</Button>}
        </div>
      </div>
    </div>
  );
}
