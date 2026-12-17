"""Read-only live audit of the worker against the open Tally and the Tracksheet site.

Adapts to whichever company is open in Tally (branch = its saved link).
"""
import io
import json
import sys
import time

from compare.tally_gateway import current_company
from compare.worker import Worker

SITE = "https://aryabhangytracksheetdemo.vercel.app"
ALUVA = "Arya Bhangy Motors, Aluva - (2025-2026)"
ANGA = "Arya Bhangy Motors,Angamally Branch - (2025-2026)"
LINKS = {ALUVA: "Aluva", ANGA: "Angamaly"}
TYPES_BY_COMPANY = {
    ALUVA: [
        "Claim Bill-Labour",
        "Claim Bill-Parts",
        "Hirise Invoice Service",
        "SERVICE BILL ( NEW)",
        "SERVICE BILL (NEW)",
        "SERVICE BILL - GST MARAMPILLY",
        "SERVICE BILL -GST",
        "Service GST",
    ],
    ANGA: ["Hirise Invoice Service", "SERVICE BILL (NEW)", "SERVICE BILL -GST"],
}

COMPANY = current_company()
BRANCH = LINKS[COMPANY]
OTHER = "Aluva" if BRANCH == "Angamaly" else "Angamaly"
TYPES = TYPES_BY_COMPANY[COMPANY]
print("OPEN COMPANY:", COMPANY, "| branch:", BRANCH, flush=True)


def run(*commands):
    lines = [json.dumps(c) for c in commands] + [json.dumps({"cmd": "shutdown"})]
    out = io.StringIO()
    worker = Worker(stdin=io.StringIO("\n".join(lines) + "\n"), stdout=out)
    worker._watch_tally = lambda: None
    worker.run()
    return [json.loads(x) for x in out.getvalue().splitlines() if x.strip()]


def last(events, name):
    found = [e for e in events if e.get("event") == name]
    return found[-1] if found else None


def compare_cmd(start, end, branch, links=LINKS, types=None):
    return {
        "cmd": "compare.run",
        "from": start,
        "to": end,
        "branch": branch,
        "voucher_types": TYPES if types is None else types,
        "company_branch_by_company": links,
    }


def summary(events):
    err = last(events, "error")
    res = last(events, "compare.result")
    if err:
        return {"error": err["message"].replace("\n", " | ")}
    if not res:
        return {"error": "no result event"}
    keys = ("branch", "track_rows", "tally_rows", "uncovered_rows", "added", "removed", "check", "keep")
    return {k: res.get(k) for k in keys if k in res}


def days_of(events):
    res = last(events, "compare.result") or {}
    return sorted({str(r.get("date") or r.get("on") or "")[:10] for r in res.get("rows", [])} - {""})


results = []


def record(name, expect, actual, ok):
    results.append((name, expect, actual, ok))
    print(("PASS " if ok else "FAIL "), name, "->", actual, flush=True)


ev = run({"cmd": "ping"})
record("L01 worker ping", "pong", ev[0]["event"], ev[0]["event"] == "pong")

out = io.StringIO()
lines = [
    json.dumps({"cmd": "settings.check", "tally_port": "9000", "website": SITE, "company_branch_by_company": LINKS}),
    json.dumps({"cmd": "branches.load"}),
    json.dumps({"cmd": "shutdown"}),
]
worker = Worker(stdin=io.StringIO("\n".join(lines) + "\n"), stdout=out)
worker._watch_tally = lambda: None
worker.run()
ev = [json.loads(x) for x in out.getvalue().splitlines() if x.strip()]
chk = last(ev, "settings.checked") or {}
record("L02 Tally + website connection check", "both ok", (chk.get("tally_online"), chk.get("website_ok")), bool(chk.get("tally_online")) and bool(chk.get("website_ok")))
br = last(ev, "branches.loaded") or {}
record("L03 Linked branch preselected from open company", BRANCH, br.get("preferred"), br.get("preferred") == BRANCH)

ev = run({"cmd": "voucher_types.list"})
vt = last(ev, "voucher_types.loaded") or {}
record("L04 Tally voucher-type list loads", "non-empty list", len(vt.get("names", [])), bool(vt.get("names")))

t = time.time()
ev = run(compare_cmd("2026-10-01", "2026-10-31", BRANCH))
s1 = summary(ev)
record(f"L05 Compare {BRANCH} 01-31 Oct 2026", "result with rows", (s1, round(time.time() - t, 1)), "error" not in s1 and (s1.get("tally_rows") or 0) > 0)

ev = run(compare_cmd("2026-10-01", "2026-10-31", BRANCH))
s2 = summary(ev)
record("L06 Repeat run gives identical counts", s1, s2, s1 == s2 and "error" not in s2)

ev = run(compare_cmd("2026-10-15", "2026-10-15", BRANCH))
s3 = summary(ev)
record("L07 Single day 15 Oct", "result", s3, "error" not in s3)

ev = run(compare_cmd("2026-10-10", "2026-10-20", BRANCH))
s4 = summary(ev)
record("L08 Mid-month span 10-20 Oct", "result", s4, "error" not in s4)

a = summary(run(compare_cmd("2026-10-01", "2026-10-15", BRANCH)))
b = summary(run(compare_cmd("2026-10-16", "2026-10-31", BRANCH)))
whole = s1.get("tally_rows")
parts = (a.get("tally_rows") or 0) + (b.get("tally_rows") or 0)
record("L09 Tally rows 1-15 + 16-31 == 1-31", whole, (a.get("tally_rows"), b.get("tally_rows"), parts), whole == parts)

ev = run(compare_cmd("2026-10-15", "2026-10-15", OTHER))
s = summary(ev)
record(f"L10 Wrong branch ({OTHER}) refused", "error: differ", s, "differ" in str(s.get("error", "")))

ev = run(compare_cmd("2026-10-15", "2026-10-15", BRANCH, links={}))
s = summary(ev)
record("L11 Unlinked company refused", "error: not linked", s, "not linked" in str(s.get("error", "")))

ev = run(compare_cmd("2026-10-15", "2026-10-15", BRANCH, types=[]))
s = summary(ev)
record("L12 No voucher types refused", "error: Settings", s, "Settings" in str(s.get("error", "")))

ev = run(compare_cmd("2026-10-20", "2026-10-10", BRANCH))
s = summary(ev)
record("L13 From after To refused", "error", s, "after" in str(s.get("error", "")))

ev = run(compare_cmd("2026-10-15", "2026-10-15", "All branches"))
s = summary(ev)
record("L14 'All branches' resolves to linked branch", BRANCH, s, s.get("branch") == BRANCH)

ev = run(compare_cmd("2026-11-16", "2026-11-16", BRANCH))
s = summary(ev)
record("L15 Compare 16 Nov 2026", "result", s, "error" not in s)

ev = run(compare_cmd("2026-12-01", "2026-12-10", BRANCH))
s = summary(ev)
record("L16 Compare 1-10 Dec 2026", "result", s, "error" not in s)

ev = run(compare_cmd("2026-09-01", "2026-09-30", BRANCH))
s = summary(ev)
record("L17 Compare 1-30 Sep 2026 (month with days other than 1/2/31)", "result", s, "error" not in s)

print("\nTOTAL", sum(1 for r in results if r[3]), "/", len(results))
json.dump([[r[0], str(r[1]), str(r[2]), r[3]] for r in results], open("_live_audit_out.json", "w"), indent=1)
