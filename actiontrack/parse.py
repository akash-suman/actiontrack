"""Parse meeting notes into action items. Pure functions, no I/O except read_note."""
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from calendar import monthrange

MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
WEEKDAYS = {d: i for i, d in enumerate("mon tue wed thu fri sat sun".split())}
NOBODY = {"someone", "tbd", "everyone", "team", "all", "anyone", "nobody", "owner", "the team"}
STOP = {"the", "a", "an", "to", "for", "with", "of", "on", "in", "and", "our", "their"}


class MalformedNote(Exception):
    pass


@dataclass
class Item:
    owner: str | None          # resolved full name
    owner_hint: str | None     # raw name / ambiguity info
    task: str
    due: date | None
    done: bool

    @property
    def key(self):
        who = self.owner or (self.owner_hint or "").split(" (")[0].lower()
        return f"{who}|{normalise(self.task)}"


@dataclass
class Note:
    path: str
    title: str
    date: date
    attendees: list = field(default_factory=list)
    items: list = field(default_factory=list)


def normalise(task):
    words = re.sub(r"'s\b", "", task.lower())
    words = re.findall(r"[a-z0-9]+", words)
    return " ".join(w for w in words if w not in STOP)


# ---------- dates ----------

def _month(tok):
    tok = tok.lower()[:3]
    return MONTHS.get(tok)


def _weekday(tok):
    tok = tok.lower()
    return WEEKDAYS.get(tok[:3]) if len(tok) >= 3 and any(
        full.startswith(tok) for full in
        "monday tuesday wednesday thursday friday saturday sunday".split()) else None


def _abs_date(s, ref=None):
    """Absolute date: ISO, '10 Sep', 'Oct 3rd', 'Monday, 14 September 2026'. Year from ref if absent."""
    s = s.strip()
    if (m := re.match(r"([A-Za-z]+),?\s+(?=\d)", s)) and _weekday(m[1]) is not None:
        s = s[m.end():]  # drop leading weekday: 'Wed 16 Sep'
    if m := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s):
        return date(*map(int, m.groups()))
    m = (re.fullmatch(r"(?P<d>\d{1,2})(?:st|nd|rd|th)?\s+(?P<m>[A-Za-z]+)\.?,?(?:\s+(?P<y>\d{4}))?", s)
         or re.fullmatch(r"(?P<m>[A-Za-z]+)\.?\s+(?P<d>\d{1,2})(?:st|nd|rd|th)?,?(?:\s+(?P<y>\d{4}))?", s))
    if not m or not _month(m["m"]):
        return None
    if m["y"]:
        year = int(m["y"])
    elif ref:
        year = ref.year
    else:
        return None
    d = date(year, _month(m["m"]), int(m["d"]))
    if not m["y"] and d < ref - timedelta(days=60):  # ref is set: no year + no ref returned above  # 'by 5 Jan' in a December meeting
        d = d.replace(year=year + 1)
    return d


def resolve_date(phrase, ref):
    """Resolve a due phrase relative to meeting date `ref`. None if not understood."""
    s = phrase.strip().lower().rstrip(".")
    if s in ("today", "eod", "end of day", "eod today"):
        return ref
    if s in ("tomorrow", "eod tomorrow", "end of day tomorrow"):
        return ref + timedelta(days=1)
    if s in ("end of the week", "end of week", "end of this week"):
        return ref + timedelta(days=(4 - ref.weekday()) % 7)
    if s == "end of next week":
        return ref + timedelta(days=7 - ref.weekday() + 4)
    if s in ("end of month", "end of the month"):
        return ref.replace(day=monthrange(ref.year, ref.month)[1])
    if m := re.fullmatch(r"mid-?\s*([a-z]+)", s):
        if mo := _month(m[1]):
            d = date(ref.year, mo, 15)
            return d if d >= ref else d.replace(year=ref.year + 1)
    if m := re.fullmatch(r"(next\s+)?([a-z]+)", s):
        wd = _weekday(m[2])
        if wd is not None:
            if m[1]:  # that weekday in the following calendar week
                return ref + timedelta(days=7 - ref.weekday() + wd)
            return ref + timedelta(days=(wd - ref.weekday() - 1) % 7 + 1)
    try:
        return _abs_date(phrase, ref)
    except ValueError:
        return None


DUE_KW = re.compile(r"(?:^|\s|[—–,;-])\s*(?:results\s+due|due|by|on|from|for)\s+", re.I)


def split_due(text, ref):
    """'send quote by Friday' -> ('send quote', date)."""
    for m in DUE_KW.finditer(text):
        d = resolve_date(text[m.end():], ref)
        if d:
            return text[:m.start()].rstrip(" ,;—–-"), d
    if m := re.search(r"\s+(tomorrow|today)$", text, re.I):
        return text[:m.start()], resolve_date(m[1], ref)
    return text, None


# ---------- owners ----------

def _resolve_name(raw, attendees, roster):
    """'Priya N.' -> ('Priya Nair', None) or (None, 'Priya? (Priya Nair / Priya Shah)')."""
    parts = raw.replace(".", "").split()
    first, initial = parts[0].lower(), (parts[1][0].lower() if len(parts) > 1 else "")

    def match(pool):
        return [n for n in pool if n.split()[0].lower() == first
                and (not initial or (len(n.split()) > 1 and n.split()[-1].lower().startswith(initial)))]

    cands = match(attendees) or match(roster)
    if len(cands) == 1:
        return cands[0], None
    if not cands:
        return raw.title(), None
    return None, f"{parts[0].title()}? ({' / '.join(sorted(cands))})"


NAME = re.compile(r"[A-Z][a-z]+(?:\s+[A-Z][a-z]*\.?)?$")


def split_owner(text):
    """Return ([raw owner names], task). Empty list = unassigned."""
    if m := re.match(r"@(\w+):\s*(.+)", text):
        return [m[1].title()], m[2]
    if m := re.match(r"(.+?)\s+to\s+(.+)", text):
        who = re.sub(r"\(.*?\)", "", m[1]).strip()
        if who.lower() in NOBODY:
            return [], m[2]
        names = [n.strip() for n in re.split(r"\s*(?:&|,|\band\b)\s*", who) if n.strip()]
        if names and all(NAME.match(n) for n in names):
            return names, m[2]
    return [], text


def build_items(text, done, ref, attendees, roster):
    raws, rest = split_owner(text.strip())
    task, due = split_due(rest.strip(), ref)
    if not raws:
        return [Item(None, None, task, due, done)]
    return [Item(*_resolve_name(r, attendees, roster), task, due, done) for r in raws]


# ---------- notes ----------

CHECKBOX = re.compile(r"^\s*[-*+]\s+\[([ xX])\]\s+(.+?)\s*$")


def parse_note(path, raw: bytes, roster=()):
    if not raw.strip():
        raise MalformedNote("empty file")
    try:
        text = raw.decode("utf-8-sig")  # tolerate a BOM from Windows editors
    except UnicodeDecodeError:
        raise MalformedNote("not valid UTF-8 text (binary?)")
    lines = text.splitlines()

    meta, body_start = {}, 0
    if lines and lines[0].strip() == "---":
        end = next((i for i, l in enumerate(lines[1:], 1) if l.strip() == "---"), None)
        if end is None:
            raise MalformedNote("unterminated front matter")
        for l in lines[1:end]:
            if ":" in l:
                k, v = l.split(":", 1)
                meta[k.strip().lower()] = v.strip().strip("\"'")
        body_start = end + 1
    else:
        for l in lines[:10]:
            if m := re.match(r"#\s*Meeting:\s*(.+)", l):
                meta["title"] = m[1].strip()
            elif m := re.match(r"(Date|Attendees):\s*(.*)", l, re.I):
                meta[m[1].lower()] = m[2].strip()

    if not meta.get("title"):
        raise MalformedNote("no meeting header")
    if "date" not in meta:
        raise MalformedNote("missing date")
    try:
        d = _abs_date(meta["date"])
    except ValueError:
        d = None
    if not d:
        raise MalformedNote(f"unparseable date: {meta['date']!r}")
    attendees = [a.strip() for a in meta.get("attendees", "").strip("[]").split(",") if a.strip()]
    note = Note(path, meta["title"], d, attendees)

    in_code = in_comment = False
    table_cols = None
    for line in lines[body_start:]:
        s = line.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if in_comment or s.startswith("<!--"):
            in_comment = "-->" not in s
            continue
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            low = [c.lower() for c in cells]
            if "owner" in low and "action" in low:
                table_cols = (low.index("owner"), low.index("action"), low.index("due") if "due" in low else None)
            elif table_cols and not set(s) <= set("|-: "):
                o, a, du = table_cols
                text = f"{cells[o]} to {cells[a]}" + (f" by {cells[du]}" if du is not None and cells[du] else "")
                note.items += build_items(text, False, d, attendees, roster)
            continue
        table_cols = None
        # Block quotes ('> - [ ] ...') never match below: items must start with a bullet or ACTION:.
        if m := CHECKBOX.match(line):
            note.items += build_items(m[2], m[1] != " ", d, attendees, roster)
        elif m := re.match(r"ACTION:\s*(.+)", s):
            note.items += build_items(m[1], False, d, attendees, roster)
    return note


def read_note(path, roster=()):
    with open(path, "rb") as f:
        return parse_note(str(path), f.read(), roster)
