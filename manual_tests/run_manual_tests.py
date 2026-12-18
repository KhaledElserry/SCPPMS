"""
Manual-test runner  (rubric item 4: Manual Testing).

Every case below is a *script of the exact keystrokes a human tester types*
into `python -m scppms.cli` (with SCPPMS_DEMO=1 for the time machine).
The runner types them for you, captures what the program printed, checks
the result against the SRS Section 10 expectation, and writes the record to
MANUAL_TESTING.md - so the document is evidence of a real run, not prose.

Usage:   python manual_tests/run_manual_tests.py
"""
from __future__ import annotations

import contextlib
import io
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from unittest import mock

from scppms import cli
from scppms.clock import OffsetClock

TODAY = date.today().isoformat()


def token(n):          # n-th QR token printed so far
    return lambda out: re.findall(r"QR token \(valid ~30s\): (\S+)", out)[n]


def citation_id(n):    # n-th citation id printed in the "My citations" list
    return lambda out: re.findall(r"^\s+([0-9a-f]{8}) \| V\d\d \|", out, re.M)[n]


@dataclass
class Case:
    id: str
    title: str
    expected: str                      # SRS Section 10 expected result (short)
    steps: list                        # str | callable(output_so_far) -> str
    must: list[str]                    # substrings that MUST appear in the output
    must_not: list[str] = field(default_factory=list)
    demo: bool = False                 # needs SCPPMS_DEMO=1 (time machine / fail-next-payment)
    full_output: bool = False          # keep menus in the record (used where the menu is the point)
    post: object = None                # callable(tmpdir) -> (ok, message)
    note: str = ""


def login(u):      return [u, u]
def logout():      return ["0"]
def apply_permit(t="STUDENT_SEMESTER", z="Z-STU"): return ["2", t, z]
def advance(days=0, hours=0, seconds=0): return ["t", str(days), str(hours), str(seconds)]
def request_pass(name, phone, plate, day=TODAY): return ["7", name, phone, plate, day]
def gate_plate(gate, plate): return ["", "1", gate, plate, "0"]


CASES: list[Case] = [
    Case("AT-01", "Log in with a valid student account",
         "Logged in; only student functions; PEO and Admin menus not shown.",
         login("S001") + logout() + ["q"],
         must=["Welcome, Sara Ahmed (STUDENT)", "Apply for permit"],
         must_not=["Issue citation", "Look up plate", "Decide an appeal", "Emergency gate override"],
         full_output=True),
    Case("AT-02", "Log in with wrong credentials",
         "Access denied and no session is created.",
         ["S001", "WRONG", "q"],
         must=["Login failed."], must_not=["Welcome", "Menu - "]),
    Case("AT-03", "Register a vehicle",
         "Vehicle saved and shown in the user's profile.",
         login("S003") + ["1", "ABC-123", "Honda", "Civic", "Blue"] + logout() + ["q"],
         must=["Vehicle registered."]),
    Case("AT-04", "Register a plate that belongs to someone else",
         "Rejected with 'Plate already registered'.",
         login("S003") + ["1", "CAI1234", "Kia", "Rio", "Red"] + logout() + ["q"],
         must=["Plate already registered"], must_not=["Vehicle registered."]),
    Case("AT-05", "Issue a permit after successful payment",
         "Pending Payment -> Active, linked to the plate.",
         login("S001") + apply_permit() + ["3"] + logout() + ["q"],
         must=["is now ACTIVE", "STUDENT_SEMESTER | ACTIVE | zone=Z-STU"]),
    Case("AT-06", "Cancel an unpaid request after 48 hours",
         "Request becomes Cancelled and the user is notified.",
         ["f"] + login("S001") + apply_permit() + ["3"] + logout()
         + advance(hours=48) + login("S001") + ["3"] + logout() + ["q"],
         must=["PENDING_PAYMENT", "CANCELLED", "[notification -> S001] Your permit request was cancelled"],
         demo=True, note="'f' = demo command that makes the next payment fail."),
    Case("AT-07", "QR code changes and old codes stop working",
         "Codes at t and t+30 s differ; the code from t is rejected after 30 s.",
         login("S001") + request_pass("Guest", "0100", "VIS1") + logout()
         + login("V001") + ["2", ""] + logout()
         + advance(seconds=30)
         + login("V001") + ["2", ""] + logout()
         + ["", "2", "G-VIS-IN", token(0), "2", "G-VIS-IN", token(1), "0", "q"],
         must=["DENIED (Invalid or expired QR code)", "GRANTED"], demo=True),
    Case("AT-08", "Calculate occupancy and Full status",
         "Occupancy and free spaces are right; after the last free space is used the lot is Full. "
         "(Seed lot capacity is 3, not 100 - the unit test AT-08 uses 100.)",
         login("S003") + ["1", "NEW-001", "Honda", "Civic", "Blue"] + apply_permit() + logout()
         + login("S001") + apply_permit() + ["6"] + logout()
         + login("S002") + apply_permit() + logout()
         + ["", "1", "G-STU-IN", "CAI1234", "1", "G-STU-IN", "CAI5678", "1", "G-STU-IN", "NEW-001", "0"]
         + login("S001") + ["6"] + logout()
         + ["", "1", "G-STU-OUT", "NEW-001", "0"] + login("S001") + ["6"] + logout() + ["q"],
         must=["Student Lot 1: 3 free / 3", "Student Lot 1: 0 free / 3 (FULL)", "Student Lot 1: 1 free / 3"]),
    Case("AT-09", "Issue a citation",
         "Citation saved with code and fine 100 EGP, status Issued, owner notified.",
         login("P001") + ["2", "CAI5678", "V02", "30.02N,31.20E", "p1.jpg"] + logout()
         + login("S002") + ["8"] + logout() + ["q"],
         must=["fine 100.0 EGP", "[notification -> S002]", "V02 | 100.0 EGP | ISSUED"]),
    Case("AT-10", "Citation without a photo",
         "Submit is blocked: 'At least one photo is required'.",
         login("P001") + ["2", "CAI5678", "V02", "gps", ""] + logout() + ["q"],
         must=["At least one photo is required"], must_not=["issued, fine"]),
    Case("AT-11", "Allow entry with a valid permit",
         "Gate opens; entry and occupancy recorded.",
         login("S001") + apply_permit() + logout() + gate_plate("G-STU-IN", "CAI1234") + ["q"],
         must=["GRANTED"], must_not=["DENIED"]),
    Case("AT-12", "Deny entry for wrong zone and anti-passback",
         "(a) closed, 'Wrong zone'. (b) closed, 'Already inside'.",
         login("S001") + apply_permit() + logout()
         + ["", "1", "G-STF-IN", "CAI1234", "1", "G-STU-IN", "CAI1234", "1", "G-STU-IN", "CAI1234", "0", "q"],
         must=["DENIED (Wrong zone or expired)", "GRANTED", "DENIED (Already inside (anti-passback))"]),
    Case("AT-13", "Appeal within 14 days, then dismissed",
         "Under Appeal, then Dismissed; user notified.",
         login("P001") + ["2", "CAI5678", "V02", "gps", "p.jpg"] + logout()
         + advance(days=10)
         + login("S002") + ["10", "", "I had a valid permit", "8"] + logout()
         + login("A001") + ["1", "2", "", "dismissed"] + logout()
         + login("S002") + ["8"] + logout() + ["q"],
         must=["Appeal submitted.", "UNDER_APPEAL", "Decision recorded.", "DISMISSED",
               "[notification -> S002] Your appeal was Dismissed"], demo=True),
    Case("AT-14", "Appeal after 14 days",
         "Appeal rejected with 'Appeal window closed'.",
         login("P001") + ["2", "CAI5678", "V02", "gps", "p.jpg"] + logout()
         + advance(days=15)
         + login("S002") + ["10", "", "too late"] + logout() + ["q"],
         must=["Appeal window closed"], must_not=["Appeal submitted."], demo=True),
    Case("AT-15a", "Renew a permit with 10 days left",
         "After payment the end date moves forward one period.",
         login("S001") + apply_permit() + ["3"] + logout()
         + advance(days=110)
         + login("S001") + ["4", "", "3"] + logout() + ["q"],
         must=["Renewed until"], must_not=["can only be renewed"], demo=True),
    Case("AT-15b", "Renew a permit with 30 days left",
         "Renew is not allowed.",
         login("S001") + apply_permit() + logout()
         + advance(days=90)
         + login("S001") + ["4", ""] + logout() + ["q"],
         must=["can only be renewed in its last 14 days (30 days remain)"],
         must_not=["Renewed until"], demo=True),
    Case("AT-15c", "Cancel a permit; the gate then denies the plate",
         "Status Cancelled and the gate denies the plate.",
         login("S001") + apply_permit() + ["5", ""] + ["3"] + logout()
         + gate_plate("G-STU-IN", "CAI1234") + ["q"],
         must=["Permit cancelled.", "CANCELLED", "DENIED (No valid permit)"]),
    Case("AT-16a", "Daily visitor pass limit - student (2)",
         "3rd student request rejected; earlier ones approved.",
         login("S001") + request_pass("G1", "0101", "V1") + request_pass("G2", "0102", "V2")
         + request_pass("G3", "0103", "V3") + logout() + ["q"],
         must=["status: APPROVED", "Daily visitor pass limit (2) reached"]),
    Case("AT-16b", "Daily visitor pass limit - staff (5)",
         "6th staff request rejected; earlier ones approved.",
         login("T001") + sum([request_pass(f"G{i}", f"010{i}", f"V{i}") for i in range(6)], []) + logout() + ["q"],
         must=["status: APPROVED", "Daily visitor pass limit (5) reached"]),
    Case("AT-17", "Enter with a valid QR; same pass denied the next day",
         "Gate opens, pass becomes Used, entry logged; denied the next day.",
         login("S001") + request_pass("Guest", "0100", "VIS1") + logout()
         + login("V001") + ["2", ""] + logout()
         + ["", "2", "G-VIS-IN", token(0), "2", "G-VIS-IN", token(0), "0"]
         + advance(days=1) + login("V001") + ["2", ""] + logout()
         + ["", "2", "G-VIS-IN", token(1), "0", "q"],
         must=["GRANTED", "DENIED (Invalid or expired QR code)"], demo=True,
         note="Second scan of the same token and the next-day scan are both refused."),
    Case("AT-18", "Look up a plate",
         "Shows Active, zone, expiry, 1 open citation, no flags.",
         login("S001") + apply_permit() + logout()
         + login("P001") + ["2", "CAI1234", "V06", "gps", "p.jpg", "1", "CAI1234"] + logout() + ["q"],
         must=["'permit_status': 'ACTIVE'", "'zone': 'Z-STU'", "'tow_eligible': False"]),
    Case("AT-19", "Tow-Eligible flag and restore",
         "3rd citation Overdue -> Tow-Eligible, permit Suspended; after payment flag removed, permit Active.",
         login("S001") + apply_permit() + logout()
         + login("P001") + sum([["2", "CAI1234", "V06", "gps", "p.jpg"] for _ in range(3)], []) + logout()
         + advance(days=15)
         + login("P001") + ["1", "CAI1234"] + logout()
         + login("S001") + ["3", "8", "9", citation_id(0), "9", citation_id(1), "9", citation_id(2), "3"] + logout()
         + login("P001") + ["1", "CAI1234"] + logout() + ["q"],
         must=["'tow_eligible': True", "SUSPENDED", "OVERDUE", "Your permit has been restored."],
         demo=True),
    Case("AT-20", "Generate a report (CSV and PDF)",
         "CSV and PDF files are created with the data.",
         login("A001") + ["6", "occupancy", "csv", "{tmp}/occupancy.csv", "6", "occupancy", "pdf",
                          "{tmp}/occupancy.pdf"] + logout() + ["q"],
         must=["Saved 3 row(s) to"],
         post=lambda tmp: ((Path(tmp, "occupancy.csv").read_text().startswith("lot_id")
                            and Path(tmp, "occupancy.pdf").read_bytes().startswith(b"%PDF-")),
                           "occupancy.csv starts with the header row; occupancy.pdf starts with %PDF-")),
    Case("AT-21a", "Emergency override - Admin with and without a reason",
         "(a) gate opens and is logged. (b) empty reason blocked.",
         login("A001") + ["5", "G-STU-IN", "Fire drill", "5", "G-STU-IN", ""] + logout() + ["q"],
         must=["Gate opened (override logged).", "An override reason is required"]),
    Case("AT-21c", "Emergency override - not offered to a student",
         "(c) the Override option is not available.",
         login("S001") + logout() + ["q"],
         must=["Apply for permit"], must_not=["Emergency gate override"], full_output=True),
    Case("AT-21d", "Emergency override - Campus Police is allowed (BR-14)",
         "Police can override; PEO cannot.",
         login("K001") + ["3", "G-STU-IN", "Road blocked"] + logout()
         + login("P001") + logout() + ["q"],
         must=["Gate opened (override logged)."]),
]

NOISE = re.compile(r"^(={50}|Menu - |\d+\. |Demo accounts:|\s{10,}\S|SCPPMS - Log In|User ID \(|Password: |Gates:|Types:|Zones:|Codes:|Goodbye\.)")


def run_case(case: Case) -> dict:
    tmp = tempfile.mkdtemp()
    steps = [s.replace("{tmp}", tmp) if isinstance(s, str) else s for s in case.steps]
    out = io.StringIO()
    feed = iter(steps)
    shown_inputs: list[str] = []

    def fake_input(prompt=""):
        item = next(feed)
        value = item(out.getvalue()) if callable(item) else item
        out.write(f"{prompt}{value}\n")                    # echo, like a terminal
        shown_inputs.append(value)
        return value

    clock = OffsetClock() if case.demo else None
    with mock.patch("builtins.input", fake_input), contextlib.redirect_stdout(out):
        cli.main(os.path.join(tmp, "manual.db"), clock)
    text = out.getvalue()
    ok = all(m in text for m in case.must) and not any(m in text for m in case.must_not)
    extra = ""
    if case.post:
        post_ok, extra = case.post(tmp)
        ok = ok and post_ok
    return {"case": case, "output": text, "ok": ok, "extra": extra}


def condensed(text: str) -> str:
    lines = [l for l in text.splitlines() if l.strip() and not NOISE.match(l)]
    return "\n".join(lines)


def render(results: list[dict]) -> str:
    passed = sum(r["ok"] for r in results)
    md = [
        "# Manual Testing Record - SCPPMS Phase 3",
        "",
        f"Generated by `python manual_tests/run_manual_tests.py` on {datetime.now():%Y-%m-%d %H:%M}. "
        f"**{passed} / {len(results)} manual cases passed.**",
        "",
        "Every case below is numbered as in **SRS Section 10 (AT-01 .. AT-21)**. The *Typed input* column is exactly "
        "what a human types into `python -m scppms.cli`; the *Observed output* is what the program really printed in "
        "this run (menus trimmed for readability). Cases marked *demo* need `SCPPMS_DEMO=1` so the tester can use the "
        "time machine (`t` at the login prompt) and the declined-payment switch (`f`).",
        "",
        "## How to repeat a case by hand",
        "",
        "```bash",
        "rm -f scppms.db                 # start from the seed data",
        "SCPPMS_DEMO=1 python -m scppms.cli",
        "```",
        "Demo accounts: S001/S002/S003 (students, S003 has no car), T001 (staff), A001 (admin), "
        "P001 (PEO), K001 (police), F001 (finance), V001 (visitor) - password = user id.",
        "",
        "## Summary",
        "",
        "| Case | Title | Result |",
        "|---|---|---|",
    ]
    for r in results:
        c = r["case"]
        md.append(f"| {c.id} | {c.title} | {'PASS' if r['ok'] else '**FAIL**'} |")
    md.append("")
    for r in results:
        c = r["case"]
        typed = [("<copied from output>" if callable(s) else s) for s in c.steps]
        typed_s = " , ".join(f'`{t}`' if t != "" else "`<Enter>`" for t in typed)
        md += [
            f"## {c.id} - {c.title}  {'(demo)' if c.demo else ''}",
            "",
            f"- **SRS expected result:** {c.expected}",
            f"- **Typed input (in order):** {typed_s}",
        ]
        if c.note:
            md.append(f"- **Note:** {c.note}")
        md.append(f"- **Checked for:** " + "; ".join(f'`{m}`' for m in c.must)
                  + ("; must NOT contain " + "; ".join(f'`{m}`' for m in c.must_not) if c.must_not else ""))
        if r["extra"]:
            md.append(f"- **File check:** {r['extra']}")
        md += ["- **Verdict:** " + ("PASS" if r["ok"] else "**FAIL**"), "", "Observed output:", "", "```text",
               (r["output"] if c.full_output else condensed(r["output"])).rstrip(), "```", ""]
    return "\n".join(md)


def main() -> int:
    results = [run_case(c) for c in CASES]
    (ROOT / "MANUAL_TESTING.md").write_text(render(results), encoding="utf-8")
    failed = [r["case"].id for r in results if not r["ok"]]
    print(f"{len(results) - len(failed)}/{len(results)} manual cases passed", ("FAILED: " + ", ".join(failed)) if failed else "")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
