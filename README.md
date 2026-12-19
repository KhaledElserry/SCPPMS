# SCPPMS - Smart Campus Parking & Permit Management System

Phase 3 - Design, Code Prototype Implementation and Testing. Team T6, Software Engineering,
Faculty of Computing and AI, Cairo University.

A runnable Python prototype of the system in the SRS (Phases 1-2). Standard library only at runtime.

## Team Members

* Mohamed Mohamed Mahmoud Abdeldayem — ID: 20255040
* Khaled Omar Abdelmoneam — ID: 20255061
* Mahmoud Khaled Mohamed — ID: 20256089
* Mohamed Ibrahim Said — ID: 20255087
* Abdelrhman Ali Anwer — ID: 20255036

## Run it

```bash
python -m scppms.web                       # web UI at http://127.0.0.1:8000 (same database and controllers as the CLI)
python -m scppms.web --demo                # + demo tools in the page: skip time (48 h / 14 d rules), fail the next payment
python -m scppms.cli                       # interactive console app (creates scppms.db)
SCPPMS_DEMO=1 python -m scppms.cli         # + "time machine" for manual testing (see MANUAL_TESTING.md)

python -m unittest discover -s tests -t .  # run all tests (no install needed)
pip install -r requirements.txt && pytest  # same tests with pytest
python manual_tests/run_manual_tests.py    # replays 26 manual cases through the real CLI -> MANUAL_TESTING.md
```

The web UI and the CLI use the same `scppms.db`; run one at a time (there is no cross-process locking).
A browser walk-through of the UI is in `manual_tests/web_ui_flow.py` (optional, needs `pip install playwright`).

Demo accounts (password = user id): `S001`, `S002` (students), `S003` (student, no car), `T001` (staff),
`A001` (admin), `P001` (PEO), `K001` (police), `F001` (finance), `V001` (visitor).
New people can **create their own account** on the login page (Student, Staff or Visitor only; admin, officers and finance are
seeded). Signed in, a student or staff member follows the *Get started* checklist: register the car, pick a permit and pay,
open the **Digital pass** (a real QR code that changes every 30 s) and find the bay on the **Parking map** (zones, lots, bays,
gates, "your zone", "your car" and a route from the campus entrance). The map is public, but plates are shown only to officers
and admins. In the CLI, leave the user id blank at login to reach the gate simulator. In the web UI the **Gate Simulator** (`#/gate`, no sign-in) stands in for the ALPR / QR gate hardware; paste the QR text into it.


## Screenshots (web UI)

| | |
|---|---|
| ![Login](assets/03_web_login.png) **Sign in** | ![Create account](assets/04_web_create_account.png) **Create account** |
| ![Student dashboard](assets/05_web_student_dashboard.png) **Student: Get started checklist, vehicle, permit** | ![Digital pass](assets/06_web_digital_pass_qr.png) **Digital pass: QR changes every 30 s** |
| ![Parking map](assets/07_web_parking_map.png) **Parking map: zone, gates, bays, route** | ![Gate simulator](assets/08_web_gate_simulator.png) **Gate simulator (ALPR / QR)** |
| ![Admin reports](assets/09_web_admin_reports.png) **Admin: reports** | ![Officer](assets/10_web_officer_plate_check.png) **Officer: plate check** |

## Brief -> where to look

| Brief requirement (points) | Evidence |
|---|---|
| 1. OO architecture, MVC (20) | `scppms/models` (M), `scppms/cli.py` and `scppms/web/` (V: console and browser), `scppms/controllers` (C); pillars proven by `tests/unit/test_oop_pillars.py`; diagram conformance by `tests/unit/test_class_diagram_conformance.py`; see `DESIGN.md` |
| 2. Core feature execution (15) | Permit, access, citation/appeal/fine, visitor pass, reports: `scppms/controllers/*` (FR1-FR15) |
| 3. Data management (5) | SQLite via `scppms/persistence.py`; CSV and PDF export in `report_controller.py`; round-trip tests in `tests/integration/test_persistence.py` |
| 4. Manual testing | `MANUAL_TESTING.md` - 26 cases covering AT-01..AT-21, generated from real CLI runs |
| 5. Automated testing (bonus) | 257 tests; all **21** SRS Section 10 acceptance tests are automated (brief asks for 3) in `tests/acceptance/`; see `TESTING.md` |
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
  web/           api.py (routes, roles, JSON)  server.py (stdlib HTTP)  static/ (index.html, app.js, style.css)
tests/
  unit/ integration/ system/ acceptance/ meta/ web/   (levels from the lecture, see TESTING.md)
manual_tests/    run_manual_tests.py (CLI)   web_ui_flow.py (browser, optional)
```

## Known limitations (honest list)

* Payment gateway, SMS/e-mail, ALPR cameras and the university SSO are simulated (SRS marks them external).
* The web server handles one request at a time (a lock around the API) and binds to 127.0.0.1 only; it is a coursework
  prototype with demo passwords and a fake gateway, not something to put on a network. Sessions live in memory and end on restart.
* QR codes are drawn in the browser by a small encoder written for this project (`web/static/qr.js`, byte mode, level M, versions 1-10);
  it is tested against an independent decoder, but the course setup has no physical scanner, so the gate simulator takes the text.
* Parking slots are not stored: the map replays the granted entries and exits of each lot (a car takes the lowest free bay), so
  it always agrees with the gate log. A real lot would need sensors, because drivers do not park in the bay we assign.
* Anyone can create a Student or Staff account (the real system would verify them against the university SSO). There is no
  e-mail verification, password reset or rate limiting on sign-up and login.
* There is no concurrency control between the CLI and the web server on the same database file (the SRS NFRs about load are not exercised).
* `ParkingLot` occupancy is a counter (entries - exits), as in the class diagram; an exit with no prior entry is ignored.
* Anti-passback reads the access log linearly (fine for a prototype, would need an index at scale).
* Coverage measured with the standard-library `trace` module is about 86% of lines (a lower bound); the CLI menus are the least covered part.


## Web UI look

The web UI is a dark emerald "glass" theme over a drawn night car park (`bg.svg`), with its own SCPPMS mark,
glass panels, green gradient buttons and an icon sidebar. All assets are local files; there are no external
fonts, scripts or CDNs.
