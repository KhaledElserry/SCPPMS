# Refined design (Phase 3)

## 1. MVC

| Layer | Code | Rule that keeps it clean |
|---|---|---|
| Model | `scppms/models/` | Entities own their state machines (Permit STD1, Citation STD2, VisitorPass STD3) and rules that need no other object (48 h timeout, 14-day windows, QR window). Status fields are private; only transition methods change them. |
| Controller | `scppms/controllers/` | One class per use-case group. They orchestrate entities, the clock, the payment gateway and the notifier. No printing, no `input()`. |
| View | `scppms/cli.py`, `scppms/web/` | Reads input, calls a controller, shows the result. Business rules that used to live here (vehicle registration) were moved to `VehicleController` in this phase. The browser UI is a second view over the same controllers (see 1a). |

### 1a. The web view

```
browser (static/index.html + app.js + style.css)
   |  JSON over HTTP, bearer token
server.py   standard-library HTTP server: static whitelist, body limit, security headers, JSON errors
   |
api.py      WebApi.handle(method, path, query, body, token) -> Reply     (no sockets: unit-testable)
   |         sessions, role gate per route, ownership checks, input validation
controllers + models   exactly the objects the CLI uses (PermitController, CitationController, ...)
```

* **No business rule lives in the web layer.** A refused renewal, a full lot, a 14-day appeal window: all come from the
  model or controller and reach the page as `{"error": "..."}` (400 bad input, 401 not signed in, 403 wrong role,
  404 not found or not yours, 409 a business rule said no).
* **What the web layer must add** that a single-user CLI could ignore: sessions, role checks and ownership. The CLI
  finds permits and citations by ID prefix across *all* users, so any signed-in user could act on someone else's; the API
  returns 404 for another user's permit, citation or pass.
* **Dependency inversion again:** `InboxNotifier` replaces `ConsoleNotifier` (same `Notifier` interface) so the page can show
  notifications; the `Clock` abstraction is what lets the demo tools skip 48 hours.
* **Safety of the page:** every server string is added with `textContent` (never `innerHTML`), so a visitor name or an appeal
  reason cannot inject markup (checked in the browser run); a Content-Security-Policy forbids inline script and external hosts.
* **Concurrency:** the HTTP server is threaded (browsers open idle pre-connections that would stall a single-threaded one),
  but `WebApi.handle` takes one lock, so the model and the SQLite connection are used by one request at a time.
* **Accounts (sign-up):** `AccountController.register_account` creates Student, Staff or Visitor accounts only; asking for another
  role is refused (403), whatever the form shows. IDs and e-mails are unique ignoring case. Passwords are stored as salted
  PBKDF2-SHA256 hashes (`FakeIdentityProvider`); a database written before this change is upgraded when it is loaded.
* **Permit QR:** `AccessController.issue_permit_qr` signs `permit_id.bucket.sig` (HMAC-SHA256 with a random per-process key, 30 s
  bucket). `check_qr` accepts a visitor pass or a permit code; a permit code goes through the same rules as a plate (zone, lot full,
  anti-passback). QR is for entry gates only, exits read the plate.
* **Parking slots and map:** `AccessController.slot_occupancy` replays granted entries and exits per lot (lowest free number),
  the same trick as anti-passback, so no table and no schema change. `GET /api/map` returns zones, lots, slots and gates; plates
  appear only for officers and admins, a driver gets their own car marked `mine`. The page lays the SVG out from that data.
* **Persistence:** after every request that can change data, including a refused one (a declined payment leaves a Pending
  permit), the store is saved to SQLite.

## 2. The four OOP pillars (rubric item 1)

| Pillar | Where | Test |
|---|---|---|
| Encapsulation | private `_status`, read-only `status` property, defensive copies of `permits` / `citations` / `notifications` | `test_oop_pillars.EncapsulationTests`, `test_permit.test_status_is_read_only_encapsulation` |
| Inheritance | `User` -> `Student`, `Staff`, `Visitor`, `Admin`, `FinanceOfficer`, `Officer` | `InheritanceTests` |
| Polymorphism | `get_role()` and `get_daily_pass_limit()` (2 for students, 5 for staff) behave differently per subclass | `PolymorphismTests` |
| Abstraction | `User`, `PaymentGateway`, `Notifier`, `IdentityProvider`, `Clock` are abstract and cannot be instantiated | `AbstractionTests` |

## 3. SOLID

| Principle | How it is applied |
|---|---|
| S - Single responsibility | `Store` only holds objects; each controller owns one group of use cases; `SqliteRepository` only persists. |
| O - Open/closed | A new violation code or permit type is a table entry (`FINE_AMOUNTS`, `PERMIT_PRICES`), not a change in controller logic. A real payment gateway is a new class. |
| L - Liskov | `FakePaymentGateway`, `Mock(spec=PaymentGateway)` and a future real gateway are interchangeable; tests run the same code against fakes and mocks. |
| I - Interface segregation | Each abstraction has one method: `Clock.now`, `PaymentGateway.charge`, `Notifier.send`, `IdentityProvider.authenticate`. |
| D - Dependency inversion | Controllers receive their collaborators in the constructor; `app.py` is the only place that chooses concrete classes. Time is injected, which is why the 48 h / 14-day rules are testable without waiting. |

## 4. Differences from the Section 11 class diagram (refined design)

The diagram is implemented class by class; `test_class_diagram_conformance.py` checks it. Intentional differences:

| Diagram | Code | Why |
|---|---|---|
| `Admin.decideAppeal`, `Officer.issueCitation`, `Admin.overrideGate` | `CitationController.decide_appeal`, `CitationController.issue_citation`, `AccessController.override` | Use-case operations need the store, clock and notifier; putting them in entities would break SRP and DIP. The diagram shows only one control class; the code has six (same idea, finer split). |
| `Citation.openAppeal(reason): Appeal` | `Citation.open_appeal(now)` + `CitationController.submit_appeal` creates the `Appeal` | The entity guards the 14-day window; the controller owns object creation and storage. |
| `AccessController.gracePeriodMin` | `GRACE_PERIOD_MINUTES` in `models/permit.py` | The grace period is a property of the permit end date, not of the gate logic. |
| `Gate.open()` / `keepClosed(reason)` | `Gate.open()` / `Gate.keep_closed(reason)` with `is_open`, `last_reason` | Added in this phase so the gate's state is observable (found by the conformance test). |

## 5. Defects found and fixed while testing in this phase

| # | Found by | Defect | Fix |
|---|---|---|---|
| 1 | Reading AT-03/AT-04 | Vehicle registration lived in the CLI; the duplicate-plate rule did not exist | `VehicleController` |
| 2 | Reading AT-21 | Any user id could call `override`; BR-14 was enforced only by hiding a menu item | role check in `AccessController.override` |
| 3 | Reading AT-15 | Renewal was free (AT-15 says "after payment") and could charge before checking the window | validate -> charge -> change order |
| 4 | Boundary test | An exit from an empty lot gave occupancy -1 | `ParkingLot.record_exit` ignores it |
| 5 | Manual run of AT-19 | Plate lookup showed a Suspended permit as `NONE` | lookup reports the latest permit |
| 6 | Persistence test | Anti-passback state lived only in memory | derived from the persisted access log |
| 7 | AT-20 | FR14 asks for CSV **and** PDF; only CSV existed | `ReportController.export_pdf` (dependency-free) |
| 8 | AT-10 | Error text differed from the SRS wording | now "At least one photo is required" |
| 9 | Building the web UI | A student could buy a permit for the Staff zone (any zone id was accepted, BR-03) | `ZoneNotAllowed` check in `PermitController.apply_for_permit`, refused before any charge |
| 10 | Browser run | A refused request that had changed data (declined payment) was not saved until the next successful write | `WebApi` saves after every write attempt |
| 11 | Browser run | A single-threaded server hung on Chrome's idle pre-connections | threaded server + one lock |

## 6. Known inconsistencies in the SRS itself (to raise in the discussion, not changed silently)

* UC-01 alt flow 6a keeps the permit Pending after a failed payment, while STD1/SD1/AD1 show `paymentFailed -> Cancelled`. The code follows BR-04 (stay Pending; cancel after 48 h), which is also what AT-06 tests.
* AT-09 uses code V02 (wrong zone, 100 EGP) with "a plate with no permit", which would normally be V01 (200 EGP). The test follows the table literally.
* The 14-day appeal boundary and the lot-Full denial have no dedicated AT in Section 10; they are covered by extra unit/integration tests.
