# Testing - SCPPMS Phase 3

This document follows the structure of the course lecture **"Software Testing and JUnit"** (Part 1 basics,
Part 2 JUnit in code, Part 3 other tools, check questions). The brief allows `unittest/pytest` for Python, so every
JUnit 5 idea in the deck is mapped to its Python equivalent and then shown on a real SCPPMS test.

```bash
python -m unittest discover -s tests -t .   # 257 tests, ~2.5 s, no third-party package
pytest                                      # same tests under pytest
python -m unittest tests.acceptance.test_acceptance_all -v     # the 21 SRS acceptance tests
```

---

## PART 1 - Testing basics

### What testing does for this project (slide 2)
* **Find defects early** - testing found 8 real defects before any user did (list in `DESIGN.md` section 5; three TDD cycles are shown below).
* **Protect changes** - the 257 tests re-run in about 2 seconds after every edit (regression).
* **Document behaviour** - every acceptance test quotes the SRS row it checks: `AT-12 | (a) Z-STU permit at a Staff gate ...`.
* **Passing tests do not prove there are no bugs** - so the suite itself was tested: 13 deliberate bugs ("mutants") were
  planted one at a time (an off-by-one in the 48 h timeout, the 14-day window, `>=` -> `>` in Tow-Eligible and in "lot full",
  removed authorisation, a wrong fine, ...). The suite caught **13 of 13**.

### Error, fault, failure (slide 3) - on a real SCPPMS defect
```python
def record_exit(self):          # ERROR: the programmer forgot "what if the lot is empty?"
    self._exits += 1            # FAULT : the wrong line
# Test: lot.record_exit() on an empty lot -> expected occupancy 0, got -1      <- FAILURE
```
Debugging then located `record_exit` and added the guard. The fault could stay hidden because nobody had exited
an empty lot - exactly the "hidden fault" idea of the slide.

**Verification vs validation:** the acceptance tests check "did we build the product right" against SRS Section 10
(verification). Whether a student really wants a 30-second QR is validation and was done in Phase 1 (survey and interviews).

### Levels of testing (slide 4) - how the folders map

| Level | What is tested | SCPPMS example | Tool here | Folder | Tests |
|---|---|---|---|---|---|
| Unit | One class alone | `Permit.is_pending_timed_out` at 47:59 / 48:00 | `unittest` | `tests/unit` | 62 |
| Integration | Parts together | `PermitController` + `Permit` + a mocked gateway and notifier | `unittest` + `unittest.mock` | `tests/integration` | 68 |
| System | Whole app, black box | type into the real CLI: log in, apply, scan at the gate | scripted `input()` | `tests/system` | 15 |
| Acceptance | Does it meet the user's need? | the 21 tests of SRS Section 10 | `unittest` | `tests/acceptance` | 21 |
| (meta) | The test suite itself | lifecycle order, F.I.R.S.T. | `unittest` | `tests/meta` | 6 |
| Web layer | Routes, roles, ownership, HTTP (in-process and a real server on a free port) | a student cannot renew another student's permit (404); oversized body (413) | `unittest` + `urllib` | `tests/web` | 85 |

**Testing pyramid:** many fast unit tests at the bottom (62), more integration (68, now including accounts, slots and permit QR), fewer system (15). Acceptance
tests sit on top and are cheap here only because the clock and the gateway are injected.
**Regression testing:** the full suite is the regression suite; the mutation run above is the proof it catches regressions.

### Types of testing (slide 5)

| Split by | Type | In SCPPMS |
|---|---|---|
| What it checks | Functional | AT-05 permit issued after payment; AT-12 wrong zone denied |
| | Non-functional | AT-11 gate decision under 2 s (asserted); QR changes every 30 s (NFR); PDF/CSV export |
| How tests are designed | Black-box | `tests/system` and `tests/acceptance` use only inputs and outputs |
| | White-box | `if days_left > 14` -> tests for 13, 14, 15 days (both branches) |
| Who runs it | Manual | `MANUAL_TESTING.md` - 26 cases, typed through the CLI |
| | Automated | everything under `tests/` |

---

## PART 2 - unittest in code (JUnit 5 equivalents)

### Arrange - Act - Assert (slide 6)
```python
def test_AT05_issue_permit_after_successful_payment(self):
    # Arrange: setUp() built the world
    # Act
    permit = self.w.permits.apply_for_permit("S001", PermitType.STUDENT_SEMESTER, "Z-STU")
    # Assert
    self.assertEqual(PermitStatus.ACTIVE, permit.status)          # expected first, then actual
```

| JUnit 5 (deck) | unittest (this project) |
|---|---|
| `assertEquals(expected, actual)` | `assertEqual(expected, actual)` |
| `assertNotEquals` | `assertNotEqual` |
| `assertTrue` / `assertFalse` | `assertTrue` / `assertFalse` |
| `assertNull` / `assertNotNull` | `assertIsNone` / `assertIsNotNone` |
| `assertThrows(Ex.class, () -> ...)` | `with self.assertRaises(Ex): ...` |
| `assertAll(...)` | `with self.subTest("..."): ...` (every failing block is reported) |
| delta for doubles `assertEquals(0.3, x, 0.001)` | `assertAlmostEqual(0.3, x, delta=0.001)` |

### Annotations and lifecycle (slide 7)

| JUnit 5 | unittest | Used in |
|---|---|---|
| `@Test` | method named `test_*` | everywhere |
| `@BeforeEach` | `setUp()` | every class builds a fresh `build_world()` |
| `@AfterEach` | `tearDown()` | `test_persistence.py` closes the DB |
| `@BeforeAll` / `@AfterAll` | `setUpClass()` / `tearDownClass()` | `test_persistence.py` creates / removes a temp folder once |
| `@DisplayName` | first line of the docstring | acceptance tests quote the SRS row |
| `@Disabled("reason")` | `@unittest.skip("reason")` | shown in `tests/meta/test_lecture_patterns.py` |

`tests/meta/test_lecture_patterns.py::test_output_order_matches_slide_7` reproduces the slide's exact output order
(BeforeAll, BeforeEach, Test 1, AfterEach, BeforeEach, Test 2, AfterEach, AfterAll) and checks a new instance is created per test.

### Worked examples (slide 8)
The Calculator / ShoppingCart pattern ("class first, then its test, `setUp` creates a new object each time") is applied
to `ParkingLot` (`tests/unit/test_lot_vehicle.py`) and `Permit` (`tests/unit/test_permit.py`).

### Choosing test cases: equivalence classes and boundary values (slide 9)

| Rule | Classes | Boundary values tested | File |
|---|---|---|---|
| BR-04 unpaid permit timeout | before / after 48 h | 47:59:59, **48:00:00**, 48:00:01 | `test_permit.py` |
| BR-05 renewal window | 15+ days left / 14 or fewer | 30, 16, 15, **14**, 13, 1, 0 days left | `test_permit.py` |
| BR-07 grace period | before / after 15 min | 14:59, **15:00** | `test_permit.py` |
| BR-10 appeal window | within / after 14 days | +13 d, **+14 d**, +14 d 1 s, +15 d | `test_citation.py` |
| BR-10 overdue | due date / day after | due date 23:59, **next day 00:00** | `test_citation.py` |
| BR-12 Tow-Eligible | 0-2 overdue / 3+ | 0, 1, **2**, **3**, 4 | `test_lot_vehicle.py` |
| BR-13 lot full | free / full | capacity-1, **capacity** | `test_lot_vehicle.py` |
| BR-06 daily pass limit | student 2 / staff 5 | limit-1, **limit**, limit+1 | `test_access_and_visitors.py` |
| FR4 QR window | same / next 30 s window | +0 s, +29 s, **+30 s**, +60 s | `test_visitor_pass.py` |
| BR-09 fines | six violation codes | one row per code (V01 200 ... V06 300) | `test_citation.py` |
| invalid QR tokens | garbage / empty / forged / other pass | one case each | `test_visitor_pass.py` |

**Parameterized tests:** JUnit's `@ParameterizedTest + @CsvSource` is a table of rows run through `self.subTest(row)`.
Each row is reported separately (the suite reports 433 sub-tests inside the 257 tests).

### F.I.R.S.T. (slide 10) - proved by `tests/meta`

| Letter | Meaning | How it is enforced |
|---|---|---|
| F - Fast | hundreds of tests in seconds | the whole suite is run and timed (must be under 10 s; real: about 2 s) |
| I - Independent | no test needs another | suite is run in 3 random orders and reversed: same verdict |
| R - Repeatable | no dependence on today's date or randomness | a scan fails the build if business code calls `datetime.now()`, `date.today()` or `random` anywhere except `clock.py`; tests use `FakeClock` |
| S - Self-validating | `assert` decides pass/fail | an AST scan fails if any test contains no assertion |
| T - Timely | write the test with the code | the TDD cycles below were done in that order |

### TDD: Red - Green - Refactor (slide 10) on three real SCPPMS cases

1. **Empty-lot exit.** RED: `test_exit_from_empty_lot_never_goes_negative` -> `AssertionError: 0 != -1`.
   GREEN: `if self.get_occupancy() > 0: self._exits += 1`. REFACTOR: docstring explains why.
2. **Anti-passback after restart.** RED: `test_anti_passback_survives_a_restart` (a new controller on a reloaded store let the car in twice).
   GREEN: `_is_inside()` reads the persisted access log. REFACTOR: removed the private dict.
3. **Gate behaviour.** RED: `GateBehaviourTests` -> `AttributeError: 'Gate' object has no attribute 'open'`.
   GREEN: `Gate.open()` / `keep_closed(reason)` wired into `AccessController`.

The same RED-first order was used for `VehicleController`, `override` authorisation, paid renewal and the PDF export:
the 21 acceptance tests were written first and failed with import and assertion errors, then the code was made to pass.

---

## PART 3 - Other tools

| Tool in the deck | What we used | Example |
|---|---|---|
| Mockito `mock()` / `verify()` | `unittest.mock.Mock(spec=PaymentGateway)` / `assert_called_once_with` | `test_controllers_with_mocks.py`: a refused renewal must call `gateway.charge` **zero** times (`assert_not_called`) |
| TestNG groups / ordering | folders per level + `pytest -k`; deliberately **no** test order dependence | `pytest tests/unit` = "unit group" |
| Selenium (drives a real browser) | scripted terminal sessions: `input()` is patched and stdout captured | `tests/system/test_cli.py`; manual twin in `MANUAL_TESTING.md` |

---

## Acceptance test traceability (SRS Section 10)

| AT | FR | Automated test (`tests/acceptance/test_acceptance_all.py`) | Manual case | Note |
|---|---|---|---|---|
| 01 | FR1 | `test_AT01_...` + `tests/system` menus | AT-01 | RBAC checked in the view |
| 02 | FR1 | `test_AT02_...` | AT-02 | |
| 03 | FR2 | `test_AT03_...` | AT-03 | |
| 04 | FR2 | `test_AT04_...` | AT-04 | |
| **05 ★** | FR3 | `test_AT05_star_...` | AT-05 | |
| 06 | FR3 | `test_AT06_...` | AT-06 | demo: `f` + time machine |
| 07 | FR4 | `test_AT07_...` | AT-07 | |
| **08 ★** | FR5 | `test_AT08_star_...` | AT-08 | manual uses seed capacity 3 |
| 09 | FR6 | `test_AT09_...` | AT-09 | |
| 10 | FR6 | `test_AT10_...` | AT-10 | |
| 11 | FR7 | `test_AT11_...` | AT-11 | includes the 2-second check |
| **12 ★** | FR7 | `test_AT12_star_...` | AT-12 | |
| 13 | FR8 | `test_AT13_...` | AT-13 | |
| 14 | FR8 | `test_AT14_...` | AT-14 | |
| 15 | FR9 | `test_AT15_...` (a, b, c) | AT-15a/b/c | |
| **16 ★** | FR10 | `test_AT16_star_...` | AT-16a/b | |
| 17 | FR11 | `test_AT17_...` | AT-17 | |
| 18 | FR12 | `test_AT18_...` | AT-18 | |
| **19 ★** | FR13 | `test_AT19_star_...` | AT-19 | |
| 20 | FR14 | `test_AT20_...` | AT-20 | CSV and PDF |
| 21 | FR15 | `test_AT21_...` (a, b, c, police) | AT-21a/c/d | |

---

## Check questions (slides 12-13) answered for SCPPMS

**Part 1**
1. One method tested with no database: which level? **Unit** - e.g. `Permit.is_pending_timed_out`.
2. An old feature breaks after a change: which testing catches it? **Regression** - the full suite after every edit.
3. If all tests pass, is the program bug-free? **False** - our own suite passed while the empty-lot defect existed until a boundary test asked.
4. Wrong output users see: fault or failure? **Failure**; the fault is the wrong line behind it.
5. "Are we building the product right?" **Verification** (validation asks whether it is the right product).
6. Repeated regression checks: manual or automated? **Automated**.

**Part 2**
1. Marks a test: `@Test` in JUnit; in unittest a method named `test_*`.
2. In `assertEqual(4, calc.add(2, 2))` the expected value is **4** (first argument).
3. Runs before every test: `@BeforeEach` / `setUp()`.
4. Check an exception: `assertThrows` / `assertRaises`, e.g. `with self.assertRaises(RenewalWindowClosed)`.
5. Why must a test never depend on another? Order is not guaranteed; one failure could hide or cause others (we run the suite shuffled to prove it).
6. TDD loop: **Red** (failing test), **Green** (simplest code), **Refactor**.
7. Problems in the slide's snippet: no `@Test` (JUnit would skip it), arguments swapped (expected goes first), and the expected value is wrong (2 + 3 is 5, not 6).


## Web layer (added after Phase 3's first delivery)

* `tests/web/test_web_api.py` calls `WebApi.handle()` directly: sessions, a 403 matrix per role, ownership (404 on other users'
  permits, citations and passes), validation, the decline-then-retry payment flow, the 14-day renewal and appeal windows, the
  30-second QR window, report formats, demo-tool guards, "a refused write is still saved". Persistence is a `Mock`, so the
  tests also state *when* the API must save (`repo.save.assert_called()`).
* `tests/web/test_web_server.py` starts a real `ThreadingHTTPServer` in `setUpClass` (JUnit `@BeforeAll`) and checks the
  static whitelist and path traversal, CSP header, malformed JSON (400), oversized body (413), a bug turning into a JSON 500,
  PDF download headers and that a POST reaches the SQLite file.
* **TDD example (RED, then GREEN):** `test_student_cannot_buy_a_permit_for_the_staff_zone` was written first and failed because
  the charge was reached; the zone check was then added to `PermitController`.
* **Sign-up, permit QR and map (second web iteration):** written test-first. `test_identity_provider.py` (hashing, legacy upgrade),
  `test_account_controller.py` (roles, duplicates, validation), `test_slots_and_permit_qr.py` (slot replay, 30 s window, tampering,
  replay, entry-only), API tests for `/api/register`, `/api/map` (no plates for the public), `/api/permits/{id}/qr`, `/api/history`,
  and `test_qr_encoder.py`, which runs `qr.js` in Node and decodes every symbol (all 8 masks, versions 1-10) with a separate
  checker that verifies the Reed-Solomon blocks. A screenshot of the browser-drawn QR was also decoded with OpenCV.
  A second mutation round (15 bugs: any role may register, duplicate e-mail allowed, HMAC check dropped, anti-passback dropped for QR,
  QR at exit gates, slots assigned from the top, plates shown to everyone, ownership check dropped, ...): 15 of 15 caught.
* **Mutation check:** 13 deliberate bugs in the web layer (ownership removed, role gate removed, zone rule removed, demo guard,
  save skipped, sweeps skipped, size limit, date order, QR only for approved passes, ...): 13 of 13 caught.
* **Browser run:** `manual_tests/web_ui_flow.py` drives real Chrome through 50 checks (failed payment then retry, gate entry and
  anti-passback, officer citation, appeal with an HTML payload shown as text, admin decision, fine payment, visitor QR at the
  gate, renewal after skipping 106 days, reports and PDF download, role menus, sign-out, no horizontal scroll at 390 px, plus the new journey: sign-up validation, car, permit, QR drawn and decoded, gate, map, history, public map): 50 of 50.
  It is optional because it needs Playwright and a browser, which the course environment may not have.
