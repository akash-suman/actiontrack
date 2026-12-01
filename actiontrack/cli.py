"""actiontrack CLI: ingest, list, done, followup."""
import argparse
import json
import os
import signal
import sqlite3
import sys
from datetime import date
from pathlib import Path

from .parse import MalformedNote, read_note

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = """CREATE TABLE IF NOT EXISTS items(
  id INTEGER PRIMARY KEY, key TEXT UNIQUE, owner TEXT, owner_hint TEXT,
  task TEXT, due TEXT, status TEXT, source TEXT, last_source TEXT)"""


def load_roster():
    path = Path(os.environ.get("ACTIONTRACK_PEOPLE", ROOT / "people.json"))
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError as e:
        sys.exit(f"error: {path} is not valid JSON: {e}")


def connect(path):
    try:
        db = sqlite3.connect(path)
        db.execute(SCHEMA)
    except sqlite3.Error as e:
        sys.exit(f"error: cannot open database {path}: {e}")
    db.row_factory = sqlite3.Row
    return db


def status_of(row, today):
    if row["status"] == "done":
        return "done"
    return "overdue" if row["due"] and row["due"] < today.isoformat() else "open"


# ---------- commands ----------

def cmd_ingest(args, db, today):
    folder = Path(args.folder)
    if not folder.is_dir():
        sys.exit(f"error: {folder} is not a directory")
    roster = list(load_roster())
    notes, bad = [], []
    for p in sorted(folder.glob("*.md")):
        try:
            notes.append(read_note(p, roster))
        except MalformedNote as e:
            bad.append((p.name, str(e)))
        except OSError as e:
            bad.append((p.name, f"unreadable: {e}"))
    notes.sort(key=lambda n: (n.date, n.path))  # later meetings win

    new = 0
    for n in notes:
        src = Path(n.path).name
        for it in n.items:
            row = db.execute("SELECT * FROM items WHERE key=?", (it.key,)).fetchone()
            due = it.due.isoformat() if it.due else None
            if row is None:
                db.execute("INSERT INTO items(key,owner,owner_hint,task,due,status,source,last_source)"
                           " VALUES(?,?,?,?,?,?,?,?)",
                           (it.key, it.owner, it.owner_hint, it.task, due,
                            "done" if it.done else "open", src, src))
                new += 1
            else:
                status = "done" if it.done or row["status"] == "done" else "open"  # done is sticky
                db.execute("UPDATE items SET due=coalesce(?,due), status=?, last_source=? WHERE id=?",
                           (due, status, src, row["id"]))
    db.commit()
    total = sum(len(n.items) for n in notes)
    print(f"Parsed {len(notes)} notes, {total} action items: {new} new, "
          f"{total - new} matched items already tracked (duplicates merged).")
    if bad:
        print(f"Skipped {len(bad)} malformed note(s):")
        for name, why in bad:
            print(f"  - {name}: {why}")


def cmd_list(args, db, today):
    rows = db.execute("SELECT * FROM items ORDER BY due IS NULL, due, id").fetchall()
    out = []
    for r in rows:
        st = status_of(r, today)
        who = r["owner"] or r["owner_hint"] or "(unassigned)"
        if args.owner and args.owner.lower() not in who.lower():
            continue
        if args.status == "open" and st == "done" or args.status and args.status != "open" and st != args.status:
            continue
        if args.due_before and not (r["due"] and r["due"] < args.due_before.isoformat()):
            continue
        out.append((r["id"], st, r["due"] or "-", who, r["task"], r["source"]))
    if not out:
        print("No matching items.")
        return
    red = sys.stdout.isatty()
    print(f"{'ID':>4}  {'STATUS':8} {'DUE':10}  {'OWNER':34} {'TASK':55} SOURCE")
    for i, st, due, who, task, src in out:
        label = f"{st.upper() if st == 'overdue' else st:8}"
        if red and st == "overdue":
            label = f"\033[31m{label}\033[0m"
        task = task if len(task) <= 55 else task[:52] + "..."
        print(f"{i:>4}  {label} {due:10}  {who[:34]:34} {task:55} {src}")


def cmd_done(args, db, today):
    row = db.execute("SELECT * FROM items WHERE id=?", (args.id,)).fetchone()
    if not row:
        sys.exit(f"error: no item with id {args.id}")
    if row["status"] == "done":
        print(f"Item {args.id} is already done.")
        return
    db.execute("UPDATE items SET status='done' WHERE id=?", (args.id,))
    db.commit()
    print(f"Marked {args.id} done: {row['task']}")


def resolve_person(name, roster):
    """Full name, unique first name, or first name + last-name prefix ('Priya N.')."""
    exact = [n for n in roster if n.lower() == name.lower()]
    if exact:
        return exact[0]
    first, *rest = name.replace(".", "").lower().split() or [""]
    cands = [n for n in roster if n.split()[0].lower() == first
             and (not rest or n.split()[-1].lower().startswith(rest[-1]))]
    if len(cands) == 1:
        return cands[0]
    if cands:
        sys.exit(f"error: '{name}' is ambiguous: {', '.join(cands)}. Use the full name.")
    sys.exit(f"error: '{name}' is not in people.json")


def build_followup(person, email, db, today):
    rows = db.execute("SELECT * FROM items WHERE status='open' ORDER BY due IS NULL, due, id").fetchall()
    mine = [r for r in rows if r["owner"] == person]
    maybe = [r for r in rows if r["owner"] is None and r["owner_hint"] and person in r["owner_hint"]]
    overdue = [r for r in mine if status_of(r, today) == "overdue"]
    open_ = [r for r in mine if r not in overdue]
    if not mine and not maybe:
        return None

    def fmt(r):
        due = f" (due {r['due']})" if r["due"] else ""
        return f"  - {r['task']}{due}  [#{r['id']}, from {r['source']}]"

    first = person.split()[0]
    parts = [f"Hi {first},", "", "Here is a quick round-up of action items from our recent meetings."]
    for title, group in (("Overdue", overdue), ("Open", open_),
                         ("Owner unclear - please confirm whether these are yours", maybe)):
        if group:
            parts += ["", f"{title}:", *map(fmt, group)]
    parts += ["", "Could you reply with an update, or let me know if any of these should move to someone else?",
              "", "Thanks"]
    subject = f"Follow-up: {len(mine)} open action item(s)" + (f", {len(overdue)} overdue" if overdue else "")
    return {"to": email, "subject": subject, "body": "\n".join(parts),
            "item_ids": [r["id"] for r in mine + maybe]}


def cmd_followup(args, db, today):
    roster = load_roster()
    person = resolve_person(args.owner, roster)
    draft = build_followup(person, roster[person], db, today)
    if draft is None:
        print(json.dumps({"to": roster[person], "item_ids": []}) if args.json
              else f"{person} has no open action items. No draft needed.")
        return
    if args.json:
        print(json.dumps(draft, indent=2))
    else:
        print(f"To: {draft['to']}\nSubject: {draft['subject']}\n\n{draft['body']}")


def iso_date(v):
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD, got {v!r}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="actiontrack", description="Track action items from meeting notes.")
    p.add_argument("--db", default=os.environ.get("ACTIONTRACK_DB", "actiontrack.db"))
    p.add_argument("--today", type=iso_date, default=date.today(),
                   help="override today's date (YYYY-MM-DD) for overdue checks")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ingest", help="parse every .md note in a folder")
    s.add_argument("folder")
    s = sub.add_parser("list", help="show action items")
    s.add_argument("--owner")
    s.add_argument("--status", choices=["open", "done", "overdue"])
    s.add_argument("--due-before", type=iso_date)
    s = sub.add_parser("done", help="mark an item done")
    s.add_argument("id", type=int)
    s = sub.add_parser("followup", help="draft a follow-up email for one owner (never sends)")
    s.add_argument("owner")
    s.add_argument("--json", action="store_true", help="machine-readable draft for the Gmail MCP skill")
    if hasattr(signal, "SIGPIPE"):  # `list | head`: exit quietly like other CLI tools (POSIX only)
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    args = p.parse_args(argv)
    db = connect(args.db)
    {"ingest": cmd_ingest, "list": cmd_list, "done": cmd_done, "followup": cmd_followup}[args.cmd](args, db, args.today)
