# MrScholar built-in content

Rule-based guide content (no AI). Plain English for international students. Facts that change
(fees, test rules, visa rules) are not stated as numbers; guides say "check the official page" and link official home pages.

## Layout

- `guides/*.md` application process, stages A to K (`stage` = `A`..`K`)
- `documents/*.md` document guides (`stage` = `E`)
- `research/*.md` supervisors and writing guides (`stage` = `D` for finding/reading, `W` for writing)
- `templates/*.json` message templates
- `index.json` list of everything. Generate with `validate.py --write-index`.

## Guide file format

A Markdown file with front matter between `---` lines. Each front matter line is `key: value`
and **the value is always valid JSON** (strings in double quotes, lists as JSON arrays), so code can
parse each line with `json.loads`.

Fields: `id` (equals file name without `.md`), `title`, `stage`, `order` (int, sort order inside the folder),
`summary`, `est_time`, `tags` (list of strings), `official_links` (list of `{"label","url"}`, https only).

Body: `# Title`, then these `##` sections in order:
`## Checklist` (lines `- [ ] item`), `## Steps` (numbered `1. ...`), `## Tips` (bullets), `## Common mistakes` (bullets).

## Template file format

```json
{"id": "...", "kind": "...", "name": "...", "subject": "...", "body": "...",
 "placeholders": [{"name": "snake_case", "description": "..."}]}
```

`id` equals the file name; `kind` is one of: professor_first_contact_phd, professor_first_contact_masters_research,
professor_ra_inquiry, professor_internship_inquiry, follow_up, thank_you_after_meeting, reference_request_to_referee,
referee_brief, fee_waiver_request, deadline_extension_request, offer_acceptance, offer_decline_polite.
Placeholders are written `{snake_case}` in subject and body; every one used is declared, every one declared is used.
Fill them with plain string replacement. The first-contact emails have 120 to 250 words before filling.

## index.json

A JSON list of `{id, path, kind, title, stage}`. `kind` is `guide`, `document`, `research` or `template`.
`path` is relative to `content/`. `stage` is `null` for templates.

## Validate

```
uv run --python 3.12 python content/validate.py
```

Checks front matter, sections, links, templates, placeholders and index consistency. Exit code 0 means OK.
