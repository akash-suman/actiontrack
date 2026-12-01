# Tasks: actiontrack

Phase 3 of SDD. Each task maps to spec requirements / acceptance criteria.

- [x] T1 Date expression resolver (R1, AC5)
- [x] T2 Note header parsing + malformed detection (E5, AC1)
- [x] T3 Action item extraction incl. code/comment/quote exclusion, tables, ACTION: (AC3, AC4)
- [x] T4 Owner parsing + attendee/roster resolution, ambiguity, multi-owner (E2, E4, E6, AC6)
- [x] T5 sqlite store, ingest with dedup + sticky done + summary report (E1, AC2, AC7)
- [x] T6 `list` with filters and overdue flag (R2, AC8)
- [x] T7 `done <id>` (R3)
- [x] T8 `followup <owner>` text/JSON draft (R4, AC9)
- [x] T9 Claude skill: JSON → Gmail MCP draft, never send (R4)
- [x] T10 `people.json` roster from sample attendees
- [x] T11 Tests for AC1–AC9
- [x] T12 Accept `for <date>` as a due keyword (R1, AC5)
- [x] T13 Exit quietly when stdout pipe closes early (R2, AC10)
- [x] T14 `followup` accepts initials / last-name prefix (R4, AC11)
- [x] T15 Robustness fixes E7–E13 (BOM, quoted front matter, unreadable entries, bad roster/db/--today)
- [x] T16 Stdlib line+branch coverage checker; tests to 100% (AC12, AC13)
