# SCPPMS - Smart Campus Parking & Permit Management System

Phase 3 - Design, Code Prototype Implementation and Testing. Team T6, Software Engineering,
Faculty of Computing and AI, Cairo University.

A runnable Python prototype of the system in the SRS (Phases 1-2). Standard library only at runtime.

## Run it

```bash
python -m scppms.cli                       # interactive console app (creates scppms.db)
SCPPMS_DEMO=1 python -m scppms.cli         # + "time machine" for manual testing (see MANUAL_TESTING.md)

python -m unittest discover -s tests -t .  # run all tests (no install needed)
pip install -r requirements.txt && pytest  # same tests with pytest
python manual_tests/run_manual_tests.py    # replays 26 manual cases through the real CLI -> MANUAL_TESTING.md
```

Demo accounts (password = user id): `S001`, `S002` (students), `S003` (student, no car), `T001` (staff),
`A001` (admin), `P001` (PEO), `K001` (police), `F001` (finance), `V001` (visitor).
Leave the user id blank at login to reach the **Gate Simulator** (stands in for the ALPR / QR gate hardware).

## Brief -> where to look

| Brief requirement (points) | Evidence |
|---|---|
| 1. OO architecture, MVC (20) | `scppms/models` (M), `scppms/cli.py` (V), `scppms/controllers` (C); pillars proven by `tests/unit/test_oop_pillars.py`; diagram conformance by `tests/unit/test_class_diagram_conformance.py`; see `DESIGN.md` |
| 2. Core feature execution (15) | Permit, access, citation/appeal/fine, visitor pass, reports: `scppms/controllers/*` (FR1-FR15) |
| 3. Data management (5) | SQLite via `scppms/persistence.py`; CSV and PDF export in `report_controller.py`; round-trip tests in `tests/integration/test_persistence.py` |
| 4. Manual testing | `MANUAL_TESTING.md` - 26 cases covering AT-01..AT-21, generated from real CLI runs |
| 5. Automated testing (bonus) | 133 tests; all **21** SRS Section 10 acceptance tests are automated (brief asks for 3) in `tests/acceptance/`; see `TESTING.md` |
| 6. Code quality (10) | SOLID, one controller per use-case group, dependency injection, type hints, docstrings that cite FR/BR/UC ids, mutation-checked tests |

## Structure

```
scppms/
  models/        entities + state machines (User tree, Vehicle, Permit, Citation, Appeal, VisitorPass, ParkingLot, Gate, ...)
  controllers/   PermitController, VehicleController, AccessController, CitationController, VisitorPassController, ReportController
  external/      abstractions + fakes: PaymentGateway, Notifier, IdentityProvider  (dependency inversion)
  clock.py       Clock / SystemClock / FakeClock / OffsetClock  (time-based rules are testable)
  store.py       in-memory repository          persistence.py  SQLite save/load
  app.py         composition root              cli.py          console view
tests/
  unit/ integration/ system/ acceptance/ meta/   (levels from the lecture, see TESTING.md)
manual_tests/    run_manual_tests.py
```

## Known limitations (honest list)

* Payment gateway, SMS/e-mail, ALPR cameras and the university SSO are simulated (SRS marks them external).
* The CLI is single-user; there is no concurrency control (the SRS NFRs about load are not exercised).
* `ParkingLot` occupancy is a counter (entries - exits), as in the class diagram; an exit with no prior entry is ignored.
* Anti-passback reads the access log linearly (fine for a prototype, would need an index at scale).
* Coverage measured with the standard-library `trace` module is about 86% of lines (a lower bound); the CLI menus are the least covered part.
