# actiontrack

Track action items from markdown meeting notes and draft follow-up emails for review.

```bash
pip install -e .            # optional: gives you the `actiontrack` command
actiontrack ingest notes/   # or: python3 -m actiontrack ingest notes/
actiontrack list --owner priya --status overdue
actiontrack list --due-before 2026-10-01
actiontrack done 42
actiontrack followup "Priya Nair"          # prints the draft
```

In Claude Code, `/actiontrack-followup Priya Nair` creates the Gmail draft through the
Gmail MCP connector. It never sends.

- Python 3.10+, no dependencies. Tests: `python3 -m unittest -v`.
- Coverage: `python3 tests/coverage_check.py` (Python 3.12+, stdlib only), 100% lines and branches.
- Edit `people.json` with real addresses before drafting real email.
- Design and acceptance criteria: [specs/](specs/) (spec-driven development).

## Sample run (`notes/`, today = 2026-10-15)
```
Parsed 31 notes, 116 action items: 93 new, 23 matched items already tracked (duplicates merged).
Skipped 4 malformed note(s):
  - 2026-09-09-notes-final-v2.md: empty file
  - 2026-10-03-sales-pipeline.md: unparseable date: 'sometime last week'
  - scratch.md: not valid UTF-8 text (binary?)
  - untitled.md: no meeting header
```
