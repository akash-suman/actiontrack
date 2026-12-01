"""Line + branch coverage for actiontrack/ using only the standard library (sys.monitoring, Python 3.12+).

Run from the repo root:  python3 tests/coverage_check.py
Runs the whole unittest suite, prints coverage per file, exits 1 unless tests pass and coverage is 100%.
"""
import dis
import os
import sys
import unittest
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "actiontrack")
mon = sys.monitoring
TOOL = mon.COVERAGE_ID
lines_hit = defaultdict(set)
arcs_hit = defaultdict(set)  # file -> {(code name, branch offset, destination offset)}


def on_line(code, line):
    if code.co_filename.startswith(SRC):
        lines_hit[code.co_filename].add(line)
    return mon.DISABLE  # one hit per line is enough


def on_branch(code, offset, dest):  # never DISABLE: we need both sides of every branch
    if code.co_filename.startswith(SRC):
        arcs_hit[code.co_filename].add((code.co_qualname, offset, dest))


def code_objects(co):
    yield co
    for c in co.co_consts:
        if hasattr(c, "co_code"):
            yield from code_objects(c)


def report(path):
    top = compile(open(path).read(), path, "exec")
    lines, branches = set(), []
    for co in code_objects(top):
        lines |= {ln for _, _, ln in co.co_lines() if ln}
        ins = list(dis.get_instructions(co))
        for i, x in enumerate(ins):
            # Skip compiler-internal jumps that coverage.py doesn't count either:
            # "exception didn't match this except clause" and "with-block __exit__ suppressed it".
            if i and ins[i - 1].opname in ("CHECK_EXC_MATCH", "WITH_EXCEPT_START"):
                continue
            if x.opname.startswith(("POP_JUMP_IF", "FOR_ITER")):
                branches.append((co.co_qualname, x.offset, x.positions.lineno, ins[i + 1].offset))
    missed_lines = sorted(lines - lines_hit[path])
    missed_br = []
    for name, off, line, fallthrough in branches:
        dests = {d for n, o, d in arcs_hit[path] if n == name and o == off}
        if fallthrough not in dests:
            missed_br.append((line, "fall-through"))
        if not dests - {fallthrough}:
            missed_br.append((line, "jump"))
    rel = os.path.relpath(path, ROOT)
    pct = lambda total, miss: 100.0 if not total else 100 * (total - miss) / total
    print(f"{rel:26} lines {len(lines):4} missed {len(missed_lines):3} ({pct(len(lines), len(missed_lines)):5.1f}%)"
          f"   branches {2 * len(branches):4} missed {len(missed_br):3} ({pct(2 * len(branches), len(missed_br)):5.1f}%)")
    if missed_lines:
        print("   missed lines:", missed_lines)
    if missed_br:
        print("   missed branches (line, side):", sorted(set(missed_br)))
    return not missed_lines and not missed_br


def main():
    mon.use_tool_id(TOOL, "actiontrack-coverage")
    mon.register_callback(TOOL, mon.events.LINE, on_line)
    mon.register_callback(TOOL, mon.events.BRANCH, on_branch)
    mon.set_events(TOOL, mon.events.LINE | mon.events.BRANCH)
    os.chdir(ROOT)
    sys.path.insert(0, ROOT)
    result = unittest.main(module=None, argv=["coverage_check", "discover", "-s", "tests", "-t", "."], exit=False).result
    mon.set_events(TOOL, 0)
    mon.free_tool_id(TOOL)
    print()
    full = all([report(os.path.join(SRC, f)) for f in sorted(os.listdir(SRC)) if f.endswith(".py")])
    sys.exit(0 if full and result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
