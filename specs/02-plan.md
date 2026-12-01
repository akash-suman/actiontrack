# Plan: actiontrack

Phase 2 of SDD. Implements [01-spec.md](01-spec.md).

## Stack
Python 3.10+ standard library only: `argparse`, `sqlite3`, `re`, `datetime`, `json`,
`unittest`. No third-party dependencies.

## Layout
```
actiontrack/
  parse.py      # note parsing, owner + due-date extraction (pure functions)
  cli.py        # sqlite store + the four commands
  __main__.py   # python -m actiontrack
people.json     # roster: full name -> email (edit before real use)
.claude/skills/actiontrack-followup/SKILL.md   # Gmail MCP draft step
tests/test_actiontrack.py
```

## Data model (sqlite, default `./actiontrack.db`, override `--db` / `ACTIONTRACK_DB`)
```
items(id INTEGER PRIMARY KEY, key TEXT UNIQUE, owner TEXT, owner_hint TEXT,
      task TEXT, due TEXT, status TEXT, source TEXT, last_source TEXT)
```
- `owner`: resolved full name, NULL if unassigned or ambiguous.
- `owner_hint`: raw name + candidates for ambiguous owners, e.g. `Priya? (Priya Nair / Priya Shah)`.
- `key`: dedup key = owner identity + `|` + normalised task.

## Parsing pipeline (parse.py)
1. Read bytes → decode UTF-8 strictly → `MalformedNote` on failure / empty.
2. Header: front matter block or `# Meeting:` / `Date:` / `Attendees:` lines.
   No title → malformed; date must parse to an absolute date → else malformed.
3. Walk lines, tracking fenced-code and HTML-comment state; drop `>` lines.
4. Match checkbox bullets, `ACTION:` lines and `Owner|Action|Due` table rows.
5. Split `Owner to task`, `@owner: task`; strip `(with X)`; split `&`/`and`/`,` owners.
6. Extract due: try each `by|due|on|from` keyword left→right, first whose remainder
   fully parses as a date expression wins; also bare trailing `tomorrow`/`today`.
7. Resolve owner names against attendees, then roster (initial disambiguates).

## Ingest (cli.py)
Parse all notes, sort by (meeting date, filename) so later meetings win, upsert by key.
`done` is sticky. Report malformed files.

## "Today"
`--today YYYY-MM-DD` global flag (default: system date) so overdue logic is testable.

## Gmail
CLI cannot reach MCP connectors, so `followup --json` emits the draft and the
Claude skill calls the Gmail connector's create-draft tool. The skill must never call
a send tool.
