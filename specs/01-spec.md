# Spec: actiontrack

Status: approved · Phase 1 of SDD (spec → plan → tasks → code)

## Problem
Meeting notes pile up as markdown files. Action items get lost and follow-up
emails are written late or never. `actiontrack` reads the notes, tracks the
action items, and drafts follow-up emails for a human to review.

## Users
A team lead who keeps meeting notes in one folder and wants one place to see
who owes what, and a draft email per person to chase it.

## Input format (what a "meeting note" is)
A `.md` file with:
- a title: `# Meeting: <title>` or YAML front matter `title:`
- a date: `Date: <date>` or front matter `date:` — **required**
- attendees: `Attendees: A B, C D` or front matter `attendees: [A B, C D]` — optional
- action items anywhere in the body, as checkbox bullets:
  `- [ ] Priya to send the revised quote by Friday` (`-`, `*` or `+`, any indent;
  `[x]`/`[X]` = done). Also accepted: a markdown table with `Owner | Action | Due`
  columns, and lines starting `ACTION:`.

Lines inside fenced code blocks, HTML comments (`<!-- -->`) and block quotes (`>`)
are **not** action items (they are examples, cut items or quoted wishes).

## Commands

### R1 `actiontrack ingest <folder>`
- Parses every `*.md` file in the folder (non-recursive). Other extensions are ignored.
- For each item stores: id, owner, task, due date, status (`open`/`done`), source file.
- Due phrases are resolved to real ISO dates relative to the meeting date:
  ISO dates, `10 Sep`, `Oct 3rd`, `Wed 16 Sep`, `Friday`/`Wed` (next such day strictly
  after the meeting), `next Tuesday` (that weekday in the following week),
  `tomorrow`, `EOD`/`today`, `EOD tomorrow`, `end of the week` (Friday),
  `end of next week` (Friday of next week), `end of month`, `mid-October` (15th).
  Keywords: `by`, `due`, `on`, `from`, `for`, or a bare trailing `tomorrow`/`today`.
  A keyword only counts if everything after it is a date expression, so
  `review the email for accessibility` gets no due date.
  Unresolvable phrases → no due date (text stays in the task). Impossible dates
  (`31 Feb`) count as unresolvable. A day-month with no year that would land more
  than 60 days before the meeting rolls into next year (`5 Jan` in a December meeting).
- Re-running ingest is idempotent: no duplicate rows, `done` status is never reopened.
- Prints a summary: notes parsed, items new/updated, and every skipped file with a reason.

### R2 `actiontrack list [--owner X] [--status open|done|overdue] [--due-before YYYY-MM-DD]`
- Table: id, status, due, owner, task, source.
- `open` = not done; `overdue` = open and due < today. Overdue rows are shown as
  `OVERDUE` (red on a TTY).
- `--owner` is a case-insensitive substring match on the owner (or the raw name for
  ambiguous items). `--due-before` is exclusive and drops items with no due date.
- Output can be piped (`| head`, `| less`); closing the pipe early exits quietly,
  with no traceback.

### R3 `actiontrack done <id>`
Marks the item done. Unknown id → error, exit 1.

### R4 `actiontrack followup <owner>`
- Resolves `<owner>` to one person in the roster (`people.json`), case-insensitive:
  full name; first name if unique; or first name + start of the last name, the same
  way notes write it (`Priya N`, `Priya N.`, `priya sh`). Ambiguous → error listing
  candidates, exit 1. No match → error, exit 1.
- Builds one email covering the person's overdue and open items, plus a
  "please confirm" section for items whose owner was ambiguous but could be them.
- Prints the draft (`--json` for `{to, subject, body, item_ids}`).
- The bundled Claude skill `actiontrack-followup` turns that JSON into a **Gmail
  draft through the Gmail MCP connector. It never sends.**
- No open items → says so, no draft.

## Edge cases (must handle)
| # | Case | Behaviour |
|---|------|-----------|
| E1 | Same item repeated across meetings (wording varies a little) | Merged into one item keyed on owner + normalised task (lower-case, punctuation and stop-words removed, due phrase stripped). Later meeting wins for due date; done in any meeting → done. |
| E2 | No owner (`Someone`, `TBD`, `Everyone`, `Team`, no `X to …`) | Stored with owner empty, listed as `(unassigned)`, never emailed. |
| E3 | No due date / unresolvable | Stored with no due date; never overdue. |
| E4 | Two people with same first name (Priya Nair / Priya Shah, Rahul Mehta / Rahul Verma) | Resolve using initial (`Priya N.`) and meeting attendees. If still >1 candidate → owner marked ambiguous (`Priya?`), shown with candidates, included in each candidate's follow-up as "please confirm". |
| E5 | Malformed note (empty, binary/undecodable, no header, missing or unparseable date) | Skipped and reported with reason; ingest continues and exits 0. |
| E6 | Multiple owners (`Anita & Rahul to …`) | One item per owner. |
| E7 | Note saved with a UTF-8 BOM, or with Windows line endings | Parsed normally. |
| E8 | Quoted front-matter values (`date: "2026-09-16"`) | Quotes are stripped. |
| E9 | Unterminated front matter, date with no year, impossible date (`2026-02-30`) | Malformed (E5). |
| E10 | A `*.md` entry that can't be read (e.g. a directory named `x.md`) | Reported as unreadable and skipped. |
| E11 | Owner name not among attendees or roster | Kept as written; listed, but `followup` can't address it. |
| E12 | `people.json` missing / invalid JSON | Missing → `followup` reports the name isn't in the roster. Invalid → clear error, exit 1. |
| E13 | Database file can't be opened, bad `--today` value | Clear error, exit 1/2, no traceback. |

## Out of scope
Sending email, recurring sync, editing notes, a UI, multi-year roll-over heuristics.

## Acceptance criteria (tested in `tests/test_actiontrack.py`)
- AC1 Ingesting `notes/` skips exactly the empty, binary, header-less and
  undated notes (4 files) with reasons, and ignores the `.txt` file.
- AC2 The Acme revised-quote item appears once and is `done`.
- AC3 Items in code fences, HTML comments and block quotes are not stored.
- AC4 `*`/`+`/nested bullets, table rows and `ACTION:` lines are stored.
- AC5 Due phrases resolve as in R1 (unit table); `schedule cutover for Saturday 10 Oct`
  gets due 2026-10-10 and `review the welcome email for accessibility` gets none.
- AC6 `Priya to sign off the cutover checklist` (both Priyas attended) is ambiguous;
  `Priya N. to notify customers` resolves to Priya Nair.
- AC7 Ingest twice → same row count; `done` survives re-ingest.
- AC8 `list --status overdue` only returns open items due before today.
- AC9 `followup Priya` fails as ambiguous; `followup "Priya Nair"` returns JSON
  addressed to her roster email containing her overdue items.
- AC10 `actiontrack list | head -1` prints the header and nothing on stderr.
- AC11 `followup "Priya N."` and `followup "priya s"` resolve to Priya Nair and
  Priya Shah; `followup "Priya X"` fails as not found.
- AC12 Edge cases E7–E13 each have a test.
- AC13 The suite reaches 100% line and branch coverage of `actiontrack/`
  (`python3 tests/coverage_check.py`, Python 3.12+, standard library only).
