"""Acceptance tests AC1-AC9 from specs/01-spec.md. Run: python3 -m unittest -v"""
import contextlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

from actiontrack.cli import main
from actiontrack.parse import resolve_date, parse_note

NOTES = str(Path(__file__).resolve().parent.parent / "notes")
TODAY = "2026-10-15"


def run(*argv, db):
    out = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out):
        try:
            main(["--db", db, "--today", TODAY, *argv])
        except SystemExit as e:
            code, msg = e.code, e.code
            if isinstance(msg, str):
                out.write(msg)
                code = 1
    return code, out.getvalue()


class Acceptance(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "t.db")
        self.code, self.ingest_out = run("ingest", NOTES, db=self.db)

    def rows(self, where="1", *args):
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        return con.execute(f"SELECT * FROM items WHERE {where}", args).fetchall()

    def test_ac1_malformed_skipped_and_reported(self):
        self.assertEqual(self.code, 0)
        self.assertIn("Skipped 4 malformed", self.ingest_out)
        for name in ("2026-09-09-notes-final-v2.md", "scratch.md", "untitled.md", "2026-10-03-sales-pipeline.md"):
            self.assertIn(name, self.ingest_out)
        self.assertFalse(self.rows("task LIKE '%venue%'"))  # .txt ignored

    def test_ac2_duplicates_merged(self):
        rows = self.rows("task LIKE '%revised quote%'")
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["owner"], rows[0]["status"]), ("Priya Nair", "done"))

    def test_ac3_code_comment_quote_excluded(self):
        self.assertFalse(self.rows("task LIKE '%hardware tokens%'"))
        self.assertFalse(self.rows("task LIKE '%remediate%'"))
        refund = self.rows("task LIKE '%refund%'")
        self.assertEqual(len(refund), 1)
        self.assertIsNone(refund[0]["due"])  # the quoted line had 'by Friday'; the real one has no date

    def test_ac4_bullet_variants_table_action(self):
        expect = {"validate targets against the budget": "2026-10-05",  # nested
                  "run the customer survey": "2026-10-15",  # '*' + 'results due'
                  "propose the on-call rotation": "2026-10-15",  # '+' + 'mid-October'
                  "Refresh the brand kit": "2026-10-09",  # table row
                  "circulate the offsite summary": "2026-10-01"}  # ACTION: ... tomorrow
        for task, due in expect.items():
            r = self.rows("task=?", task)
            self.assertEqual(len(r), 1, task)
            self.assertEqual(r[0]["due"], due, task)

    def test_ac5_date_resolution(self):
        ref = date(2026, 9, 1)  # Tuesday
        cases = {"Friday": "2026-09-04", "Thursday": "2026-09-03", "Tuesday": "2026-09-08",
                 "Wed": "2026-09-02", "next Tuesday": "2026-09-08", "tomorrow": "2026-09-02",
                 "EOD": "2026-09-01", "EOD tomorrow": "2026-09-02", "end of the week": "2026-09-04",
                 "end of next week": "2026-09-11", "end of month": "2026-09-30",
                 "mid-October": "2026-10-15", "10 Sep": "2026-09-10", "Oct 3rd": "2026-10-03",
                 "Wed 16 Sep": "2026-09-16", "2026-09-08": "2026-09-08", "15 October": "2026-10-15"}
        for phrase, want in cases.items():
            self.assertEqual(str(resolve_date(phrase, ref)), want, phrase)
        self.assertIsNone(resolve_date("sometime soon", ref))
        # 'for <date>' counts only when the rest is a date
        self.assertEqual(self.rows("task='schedule cutover'")[0]["due"], "2026-10-10")
        self.assertIsNone(self.rows("task='review the welcome email for accessibility'")[0]["due"])

    def test_ac6_same_first_name(self):
        amb = self.rows("task='sign off the cutover checklist'")[0]
        self.assertIsNone(amb["owner"])
        self.assertIn("Priya Nair", amb["owner_hint"])
        self.assertIn("Priya Shah", amb["owner_hint"])
        self.assertEqual(self.rows("task LIKE 'notify customers%'")[0]["owner"], "Priya Nair")
        self.assertEqual(self.rows("task LIKE 'run the invoice rounding%'")[0]["owner"], "Priya Shah")
        # multi-owner split (E6) and unassigned (E2)
        self.assertEqual({r["owner"] for r in self.rows("task='agree on the component API'")},
                         {"Anita Desai", "Rahul Mehta"})
        self.assertIsNone(self.rows("task LIKE 'write the design-system%'")[0]["owner"])

    def test_ac7_idempotent_and_done_sticky(self):
        n = len(self.rows())
        item = self.rows("task='share the VPN guide'")[0]
        self.assertEqual(run("done", str(item["id"]), db=self.db)[0], 0)
        run("ingest", NOTES, db=self.db)
        self.assertEqual(len(self.rows()), n)
        self.assertEqual(self.rows("id=?", item["id"])[0]["status"], "done")

    def test_ac8_overdue_filter(self):
        _, out = run("list", "--status", "overdue", db=self.db)
        lines = out.splitlines()[1:]
        self.assertTrue(lines)
        for line in lines:
            self.assertIn("OVERDUE", line)
            self.assertLess(line.split()[2], TODAY)
        _, out = run("list", "--status", "done", db=self.db)
        self.assertNotIn("OVERDUE", out)

    def test_ac9_followup(self):
        code, out = run("followup", "Priya", db=self.db)
        self.assertEqual(code, 1)
        self.assertIn("ambiguous", out)
        code, out = run("followup", "Priya Nair", "--json", db=self.db)
        draft = json.loads(out)
        self.assertEqual(draft["to"], "priya.nair@example.com")
        self.assertIn("Overdue:", draft["body"])
        self.assertIn("prepare the renewal one-pager", draft["body"])
        self.assertIn("please confirm", draft["body"])

    def test_ac11_followup_initials(self):
        for name, email in (("Priya N.", "priya.nair"), ("priya s", "priya.shah"),
                            ("Rahul Ve", "rahul.verma"), ("Sam O", "sam.okafor")):
            code, out = run("followup", name, "--json", db=self.db)
            self.assertEqual(code, 0, name)
            self.assertEqual(json.loads(out)["to"], f"{email}@example.com", name)
        self.assertIn("not in people.json", run("followup", "Priya X", db=self.db)[1])

    def test_ac10_pipe_closed_early(self):
        import subprocess, sys
        root = Path(__file__).resolve().parent.parent
        r = subprocess.run(f'"{sys.executable}" -m actiontrack --db "{self.db}" list | head -1',
                           shell=True, cwd=root, capture_output=True, text=True)
        self.assertTrue(r.stdout.lstrip().startswith("ID"))
        self.assertEqual(r.stderr, "")

    def test_unknown_done_id(self):
        self.assertEqual(run("done", "9999", db=self.db)[0], 1)

    def test_front_matter_note(self):
        note = parse_note("x.md", b"---\ntitle: T\ndate: 2026-09-16\nattendees: [Lena Fischer]\n---\n"
                                  b"- [ ] Lena to draft it by Friday\n")
        self.assertEqual((note.items[0].owner, str(note.items[0].due)), ("Lena Fischer", "2026-09-18"))


if __name__ == "__main__":
    unittest.main()
