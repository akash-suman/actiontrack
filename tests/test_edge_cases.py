"""Edge cases E7-E13 plus every remaining branch (AC12, AC13). Run: python3 -m unittest -v"""
import io
import json
import os
import runpy
import sys
import tempfile
import types
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from actiontrack import cli
from actiontrack.parse import (MalformedNote, _abs_date, _resolve_name, _weekday, parse_note,
                               resolve_date, split_owner)
from tests.test_actiontrack import NOTES, run

HEADER = "# Meeting: Test\nDate: 2026-09-01\nAttendees: Priya Nair, Sam Okafor\n\n"


def note(body, header=HEADER):
    return parse_note("t.md", (header + body).encode())


class Dates(unittest.TestCase):
    def test_weekday_rejects_short_and_non_weekday_words(self):
        self.assertIsNone(_weekday("we"))
        self.assertIsNone(_weekday("may"))
        self.assertEqual(_weekday("thurs"), 3)

    def test_unknown_month_and_missing_year(self):
        self.assertIsNone(_abs_date("5 Foo", date(2026, 9, 1)))
        self.assertIsNone(_abs_date("14 September"))  # no year, no meeting date to borrow from
        self.assertEqual(_abs_date("14 September 2026"), date(2026, 9, 14))

    def test_year_rollover(self):
        dec = date(2026, 12, 10)
        self.assertEqual(resolve_date("5 Jan", dec), date(2027, 1, 5))
        self.assertEqual(resolve_date("5 Jan 2026", dec), date(2026, 1, 5))  # explicit year wins
        self.assertEqual(resolve_date("mid-Jan", dec), date(2027, 1, 15))
        self.assertIsNone(resolve_date("mid-week", dec))

    def test_impossible_date_is_unresolvable(self):
        self.assertIsNone(resolve_date("31 Feb", date(2026, 1, 10)))
        self.assertEqual(note("- [ ] Sam to file it by 31 Feb\n").items[0].due, None)


class Owners(unittest.TestCase):
    def test_unknown_name_kept_as_written(self):  # E11
        self.assertEqual(_resolve_name("zoe", ["Priya Nair"], ["Sam Okafor"]), ("Zoe", None))
        self.assertEqual(_resolve_name("Cher X.", [], ["Cher"]), ("Cher X.", None))

    def test_not_an_owner(self):
        self.assertEqual(split_owner("Book the venue"), ([], "Book the venue"))
        self.assertEqual(split_owner("the hiring plan to be agreed"), ([], "the hiring plan to be agreed"))
        self.assertEqual(split_owner("(with Priya) to sort it"), ([], "(with Priya) to sort it"))

    def test_unknown_owner_listed_but_not_addressable(self):
        n = note("- [ ] Zoe to order lunch\n")
        self.assertEqual((n.items[0].owner, n.items[0].owner_hint), ("Zoe", None))


class Notes(unittest.TestCase):
    def test_bom_and_crlf(self):  # E7
        n = parse_note("t.md", b"\xef\xbb\xbf" + HEADER.replace("\n", "\r\n").encode() + b"- [ ] Sam to ship it\r\n")
        self.assertEqual((n.title, n.items[0].owner, n.items[0].task), ("Test", "Sam Okafor", "ship it"))

    def test_quoted_front_matter(self):  # E8
        n = parse_note("t.md", b"---\ntitle: 'Standup'\ndate: \"2026-09-16\"\nno colon here\n---\n- [ ] Sam to x\n")
        self.assertEqual((n.title, n.date), ("Standup", date(2026, 9, 16)))

    def test_malformed_variants(self):  # E9 + E5
        cases = {b"\xef\xbb\xbf": "no meeting header",
                 b"---\ntitle: x\ndate: 2026-09-01\n": "unterminated front matter",
                 b"# Meeting: x\nAttendees: A\n": "missing date",
                 b"# Meeting: x\nDate: 14 September\n": "unparseable date",
                 b"# Meeting: x\nDate: 2026-02-30\n": "unparseable date"}
        for raw, why in cases.items():
            with self.assertRaises(MalformedNote, msg=raw) as e:
                parse_note("t.md", raw)
            self.assertIn(why, str(e.exception))

    def test_block_quotes_ignored(self):  # AC3: quoted wishes are not action items
        n = note("> - [ ] Sam to refund customers by Friday\n>   * [x] Sam to nested quote\n"
                 "> ACTION: Sam to quoted action\n  > ACTION: Sam to indented quote\n- [ ] Sam to real one\n")
        self.assertEqual([i.task for i in n.items], ["real one"])

    def test_multiline_comment_and_tables(self):
        n = note("<!--\n- [ ] Sam to hidden task\n-->\n"
                 "| Sam | not a table we know |\n"  # row before any Owner/Action header
                 "| Owner | Action |\n|---|---|\n| Sam | table without due column |\n\n"
                 "| Action | Owner | Due |\n|:--|:--|:--|\n| empty due cell | Priya |  |\n"
                 "| dated row | Sam | 2026-09-09 |\n\n"
                 "| Owner | Task |\n|---|---|\n| Sam | no Action column, so ignored |\n")
        got = [(i.owner, i.task, i.due) for i in n.items]
        self.assertEqual(got, [("Sam Okafor", "table without due column", None),
                               ("Priya Nair", "empty due cell", None),
                               ("Sam Okafor", "dated row", date(2026, 9, 9))])


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "t.db")

    def folder(self, files):
        d = Path(self.tmp, "notes")
        d.mkdir(exist_ok=True)
        for name, text in files.items():
            Path(d, name).write_text(text)
        return str(d)

    def test_ingest_not_a_directory(self):
        code, out = run("ingest", os.path.join(self.tmp, "missing"), db=self.db)
        self.assertEqual(code, 1)
        self.assertIn("is not a directory", out)

    def test_ingest_unreadable_entry_and_clean_folder(self):  # E10
        d = self.folder({"good.md": HEADER + "- [ ] Sam to do it\n"})
        _, out = run("ingest", d, db=self.db)
        self.assertNotIn("Skipped", out)
        os.mkdir(os.path.join(d, "folder.md"))
        _, out = run("ingest", d, db=self.db)
        self.assertIn("folder.md: unreadable", out)

    def test_people_json_missing_or_invalid(self):  # E12
        with mock.patch.dict(os.environ, {"ACTIONTRACK_PEOPLE": os.path.join(self.tmp, "none.json")}):
            self.assertIn("not in people.json", run("followup", "Sam", db=self.db)[1])
        bad = Path(self.tmp, "bad.json")
        bad.write_text("{nope")
        with mock.patch.dict(os.environ, {"ACTIONTRACK_PEOPLE": str(bad)}):
            code, out = run("followup", "Sam", db=self.db)
        self.assertEqual(code, 1)
        self.assertIn("is not valid JSON", out)

    def test_bad_database_and_today(self):  # E13
        code, out = run("list", db=os.path.join(self.tmp, "no", "such", "dir.db"))
        self.assertEqual((code, "cannot open database" in out), (1, True))
        err = io.StringIO()
        with mock.patch("sys.stderr", err), self.assertRaises(SystemExit) as e:
            cli.main(["--db", self.db, "--today", "2026-99-01", "list"])
        self.assertEqual(e.exception.code, 2)
        self.assertIn("expected YYYY-MM-DD", err.getvalue())

    def test_list_filters_and_formatting(self):
        long = "write a very long task description that goes well past the fifty-five character column"
        d = self.folder({"a.md": HEADER + f"- [ ] Sam to {long} by 2026-09-02\n- [x] Priya to wrap up\n"
                                          "- [ ] Someone to tidy up\n"})
        run("ingest", d, db=self.db)
        _, out = run("list", "--owner", "sam", db=self.db)
        self.assertIn("...", out)
        self.assertNotIn("Priya", out)
        _, out = run("list", "--status", "open", db=self.db)
        self.assertNotIn("wrap up", out)
        self.assertIn("tidy up", out)
        _, out = run("list", "--due-before", "2026-09-03", db=self.db)
        self.assertEqual(len(out.splitlines()), 2)
        self.assertEqual(run("list", "--due-before", "2026-09-02", db=self.db)[1].strip(), "No matching items.")
        self.assertEqual(run("list", "--owner", "nobody", db=self.db)[1].strip(), "No matching items.")

        class Tty(io.StringIO):
            def isatty(self):
                return True
        tty = Tty()
        with mock.patch("sys.stdout", tty):
            cli.main(["--db", self.db, "--today", "2026-10-15", "list"])
        self.assertIn("\033[31mOVERDUE", tty.getvalue())

    def test_done_twice(self):
        run("ingest", NOTES, db=self.db)
        self.assertIn("Marked 6 done", run("done", "6", db=self.db)[1])
        self.assertIn("already done", run("done", "6", db=self.db)[1])

    def test_followup_text_json_and_empty(self):
        d = self.folder({"a.md": HEADER + "- [ ] Sam to ship it by 2026-12-31\n"})
        run("ingest", d, db=self.db)
        _, out = run("followup", "Sam", db=self.db)
        self.assertIn("To: sam.okafor@example.com", out)
        self.assertIn("Subject: Follow-up: 1 open action item(s)\n", out)  # nothing overdue -> no ", N overdue"
        self.assertEqual(json.loads(run("followup", "Sam", "--json", db=self.db)[1])["item_ids"], [1])
        self.assertIn("no open action items", run("followup", "Anita", db=self.db)[1])
        self.assertEqual(json.loads(run("followup", "Anita", "--json", db=self.db)[1]),
                         {"to": "anita.desai@example.com", "item_ids": []})
        self.assertIn("not in people.json", run("followup", "", db=self.db)[1])

    def test_followup_only_unclear_items(self):
        d = self.folder({"a.md": "# Meeting: x\nDate: 2026-09-01\nAttendees: Priya Nair, Priya Shah\n"
                                 "- [ ] Priya to sign off the plan\n"})
        run("ingest", d, db=self.db)
        draft = json.loads(run("followup", "Priya Shah", "--json", db=self.db)[1])
        self.assertEqual(draft["item_ids"], [1])
        self.assertIn("please confirm", draft["body"])
        self.assertNotIn("Overdue:", draft["body"])
        self.assertTrue(draft["subject"].startswith("Follow-up: 0 open action item(s)"))

    def test_platform_without_sigpipe(self):
        with mock.patch.object(cli, "signal", types.SimpleNamespace()):
            code, out = run("list", db=self.db)
        self.assertEqual((code, out.strip()), (0, "No matching items."))

    def test_python_dash_m_entry_point(self):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["actiontrack", "--db", self.db, "list"]), mock.patch("sys.stdout", out):
            runpy.run_module("actiontrack", run_name="__main__")
        self.assertIn("No matching items.", out.getvalue())


if __name__ == "__main__":
    unittest.main()
