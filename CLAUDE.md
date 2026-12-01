# CLAUDE.md

`actiontrack` — a Python CLI that reads markdown meeting notes, tracks action items in
sqlite, and drafts follow-up emails (Gmail draft via MCP skill; never sends).

## Workflow: spec-driven development (SDD)
Every change follows **spec → plan → tasks → code → tests**:
1. Update [specs/01-spec.md](specs/01-spec.md) first (requirement + edge case + acceptance criterion).
2. Update [specs/02-plan.md](specs/02-plan.md) if the design changes.
3. Add a task to [specs/03-tasks.md](specs/03-tasks.md) referencing the requirement / AC.
4. Implement, then add or extend the matching test: acceptance criteria in
   `tests/test_actiontrack.py`, edge cases in `tests/test_edge_cases.py`.
5. `python3 tests/coverage_check.py` must stay at 100% lines and branches. Untested
   code means either a missing test or dead code: delete dead code, don't test it.
Do not add behaviour that is not in the spec. If code and spec disagree, the spec wins
or gets updated in the same change.

## Commands
```bash
python3 -m unittest -v                                  # all tests
python3 tests/coverage_check.py                         # tests + line/branch coverage, must be 100%
python3 -m actiontrack ingest notes                     # parse sample notes
python3 -m actiontrack list --status overdue
python3 -m actiontrack --today 2026-10-15 list          # pin "today" for repeatable output
python3 -m actiontrack followup "Priya Nair" --json     # draft payload for the Gmail skill
```
DB defaults to `./actiontrack.db` (`--db` or `ACTIONTRACK_DB`). Roster is `people.json`
(`ACTIONTRACK_PEOPLE`).

## Code map
- `actiontrack/parse.py` — pure parsing: headers, item lines, owners, due-date resolution.
- `actiontrack/cli.py` — sqlite store and the four commands.
- `.claude/skills/actiontrack-followup/` — turns `followup --json` into a Gmail draft.

## Rules
- Standard library only. No new dependencies.
- Malformed notes are reported and skipped, never crash ingest.
- Ambiguous owners stay ambiguous (owner NULL + `owner_hint`); never guess a person.
- `done` is sticky across re-ingest.
- Email: drafts only. Never call a Gmail send tool.
- `notes/` is test fixture data; tests depend on its exact contents. Don't edit it
  without updating the tests.
