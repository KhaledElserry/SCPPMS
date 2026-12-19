"""WEB LAYER, API level (no sockets).

`WebApi.handle()` is a plain function, so every route, role rule and error
shape is tested in-process: fast, repeatable, independent (F.I.R.S.T.).
Each test gets a brand-new world in setUp() (JUnit @BeforeEach).

What is checked here is what the web layer *adds* to the controllers:
sessions, role gates, ownership, validation and the JSON error shape.
The business rules themselves are covered by the unit/integration/acceptance suites.
"""
import unittest
from datetime import timedelta
from unittest.mock import Mock

from scppms.app import App
from scppms.clock import FakeClock
from scppms.external import FakePaymentGateway
from scppms.web.api import InboxNotifier, WebApi

from tests.support import build_store


class ApiTestCase(unittest.TestCase):
    """Shared fixture: a WebApi over the standard test store with a fake clock."""

    def setUp(self):
        self.store = build_store()
        self.clock = FakeClock()
        self.gateway = FakePaymentGateway()
        self.inbox = InboxNotifier()
        self.repo = Mock()                                   # persistence is mocked: we only check it is called
        self.app = App(self.store, self.clock, self.gateway, self.inbox)
        self.api = WebApi(self.app, self.repo, self.inbox, demo=True)

    # ---- tiny DSL
    def login(self, uid):
        r = self.api.handle("POST", "/api/login", body={"user_id": uid, "password": "pw"})
        self.assertEqual(200, r.status, r.data)
        return r.data["token"]

    def call(self, method, path, uid=None, body=None, query=None, token=None):
        token = token or (self.login(uid) if uid else None)
        return self.api.handle(method, path, query=query, body=body, token=token)

    def buy_permit(self, uid="S001", zone="Z-STU", ptype="STUDENT_SEMESTER"):
        r = self.call("POST", "/api/permits", uid, {"type": ptype, "zone_id": zone})
        self.assertEqual(201, r.status, r.data)
        return r.data


class SessionTests(ApiTestCase):

    def test_login_with_right_password_returns_token_and_role(self):
        r = self.api.handle("POST", "/api/login", body={"user_id": "S001", "password": "pw"})
        self.assertEqual(200, r.status)
        self.assertEqual("STUDENT", r.data["user"]["role"])
        self.assertGreater(len(r.data["token"]), 20)

    def test_login_with_wrong_password_is_401_and_gives_no_token(self):
        r = self.api.handle("POST", "/api/login", body={"user_id": "S001", "password": "nope"})
        self.assertEqual(401, r.status)
        self.assertNotIn("token", r.data)

    def test_login_with_missing_or_non_text_fields_is_400(self):
        for body in ({}, {"user_id": "S001"}, {"user_id": 5, "password": "pw"}):
            with self.subTest(body=body):
                self.assertEqual(400, self.api.handle("POST", "/api/login", body=body).status)

    def test_protected_routes_need_a_token(self):
        for method, path in (("GET", "/api/me"), ("GET", "/api/dashboard"), ("POST", "/api/permits"), ("GET", "/api/appeals")):
            with self.subTest(path=path):
                self.assertEqual(401, self.api.handle(method, path).status)

    def test_a_forged_token_is_rejected(self):
        self.assertEqual(401, self.api.handle("GET", "/api/me", token="forged").status)

    def test_logout_invalidates_the_token(self):
        token = self.login("S001")
        self.assertEqual(200, self.api.handle("POST", "/api/logout", token=token).status)
        self.assertEqual(401, self.api.handle("GET", "/api/me", token=token).status)

    def test_unknown_endpoint_is_404_and_wrong_method_is_405(self):
        self.assertEqual(404, self.api.handle("GET", "/api/nope").status)
        self.assertEqual(405, self.api.handle("GET", "/api/login").status)


class RoleGateTests(ApiTestCase):

    def test_each_role_is_kept_out_of_other_roles_routes(self):
        cases = [  # (uid, method, path) that must be 403
            ("S001", "GET", "/api/appeals"), ("S001", "POST", "/api/override"), ("S001", "GET", "/api/plates/CAI1111"),
            ("T001", "GET", "/api/events"), ("P001", "POST", "/api/override"), ("P001", "GET", "/api/dashboard"),
            ("A001", "GET", "/api/dashboard"), ("F001", "GET", "/api/appeals"), ("V001", "GET", "/api/dashboard"),
            ("S001", "GET", "/api/reports/occupancy"),
        ]
        for uid, method, path in cases:
            with self.subTest(uid=uid, path=path):
                self.assertEqual(403, self.call(method, path, uid, body={}).status)

    def test_public_routes_need_no_sign_in(self):
        for path in ("/api/meta", "/api/occupancy", "/api/gates"):
            with self.subTest(path=path):
                self.assertEqual(200, self.api.handle("GET", path).status)

    def test_meta_lists_zones_prices_and_fines_from_the_domain(self):
        meta = self.api.handle("GET", "/api/meta").data
        self.assertEqual({"V01": 200.0, "V02": 100.0, "V03": 100.0, "V04": 300.0, "V05": 100.0, "V06": 300.0},
                         {v["code"]: v["fine"] for v in meta["violations"]})
        self.assertEqual(500.0, next(t["price"] for t in meta["permit_types"] if t["type"] == "STUDENT_SEMESTER"))


class StudentFlowTests(ApiTestCase):

    def test_apply_for_own_zone_activates_the_permit(self):
        permit = self.buy_permit()
        self.assertEqual("ACTIVE", permit["status"])
        self.assertEqual(120, permit["days_left"])
        self.assertFalse(permit["renewable"])

    def test_student_cannot_buy_a_staff_zone_permit(self):
        r = self.call("POST", "/api/permits", "S001", {"type": "STUDENT_SEMESTER", "zone_id": "Z-STF"})
        self.assertEqual(409, r.status)
        self.assertIn("not available", r.data["error"])

    def test_unknown_permit_type_is_400(self):
        r = self.call("POST", "/api/permits", "S001", {"type": "GOLD", "zone_id": "Z-STU"})
        self.assertEqual(400, r.status)

    def test_failed_payment_leaves_a_pending_permit_that_can_be_retried(self):
        token = self.login("S001")
        self.gateway.fail_next()
        r = self.call("POST", "/api/permits", token=token, body={"type": "STUDENT_SEMESTER", "zone_id": "Z-STU"})
        self.assertEqual(409, r.status)
        permits = self.call("GET", "/api/dashboard", token=token).data["permits"]
        self.assertEqual(["PENDING_PAYMENT"], [p["status"] for p in permits])
        self.assertTrue(permits[0]["can_retry_payment"])
        retry = self.call("POST", f"/api/permits/{permits[0]['id']}/retry-payment", token=token)
        self.assertEqual("ACTIVE", retry.data["status"])

    def test_renewal_is_refused_outside_the_last_14_days_and_not_charged(self):
        permit = self.buy_permit()
        charges_before = len(self.store.payments)
        r = self.call("POST", f"/api/permits/{permit['id']}/renew", "S001")
        self.assertEqual(409, r.status)
        self.assertEqual(charges_before, len(self.store.payments))

    def test_renewal_works_in_the_window(self):
        permit = self.buy_permit()
        self.clock.advance(days=106)
        r = self.call("POST", f"/api/permits/{permit['id']}/renew", "S001")
        self.assertEqual(200, r.status, r.data)
        self.assertEqual(134, r.data["days_left"])

    def test_cancel_permit(self):
        permit = self.buy_permit()
        self.assertEqual("CANCELLED", self.call("POST", f"/api/permits/{permit['id']}/cancel", "S001").data["status"])

    def test_student_cannot_touch_someone_elses_permit(self):
        permit = self.buy_permit("S001")
        for action in ("renew", "cancel", "retry-payment"):
            with self.subTest(action=action):
                r = self.call("POST", f"/api/permits/{permit['id']}/{action}", "S002")
                self.assertEqual(404, r.status)                     # 404, not 403: do not reveal the permit exists
        self.assertEqual("ACTIVE", self.store.permits[permit["id"]].status.value)

    def test_vehicle_registration_rejects_duplicates_and_blank_plates(self):
        self.assertEqual(409, self.call("POST", "/api/vehicle", "S002", {"plate": "cai1111"}).status)   # plate taken (case-insensitive)
        self.assertEqual(409, self.call("POST", "/api/vehicle", "S001", {"plate": "NEW1"}).status)      # BR-01: one vehicle
        self.assertEqual(400, self.call("POST", "/api/vehicle", "S003", {"plate": "   "}).status)
        r = self.call("POST", "/api/vehicle", "S003", {"plate": "new123", "make": "Fiat"})
        self.assertEqual((201, "NEW123"), (r.status, r.data["plate"]))

    def test_text_fields_have_a_length_limit(self):
        r = self.call("POST", "/api/vehicle", "S003", {"plate": "X" * 200})
        self.assertEqual(400, r.status)

    def test_post_saves_to_the_database_and_get_does_not(self):
        self.call("GET", "/api/occupancy")
        self.repo.save.assert_not_called()
        self.buy_permit()
        self.repo.save.assert_called()


class PersistenceOnFailureTests(ApiTestCase):

    def test_a_refused_request_that_changed_data_is_still_saved(self):
        """A declined payment leaves a Pending permit in memory; it must reach the database too."""
        self.gateway.fail_next()
        r = self.call("POST", "/api/permits", "S001", {"type": "STUDENT_SEMESTER", "zone_id": "Z-STU"})
        self.assertEqual(409, r.status)
        self.repo.save.assert_called()

    def test_requests_rejected_before_doing_anything_do_not_write(self):
        self.api.handle("POST", "/api/permits", body={})                         # 401
        self.call("GET", "/api/appeals", "S001")                                  # 403
        self.api.handle("POST", "/api/nope")                                      # 404
        self.api.handle("GET", "/api/login")                                      # 405
        self.repo.save.assert_not_called()


class CitationFlowTests(ApiTestCase):

    def issue(self, plate="CAI1111", code="V04", photo="a.jpg"):
        return self.call("POST", "/api/citations", "P001", {"plate": plate, "code": code, "gps": "Lot A", "photo": photo})

    def test_officer_issues_citation_and_owner_sees_it_with_the_right_fine(self):
        r = self.issue()
        self.assertEqual((201, 300.0), (r.status, r.data["fine"]))
        mine = self.call("GET", "/api/dashboard", "S001").data["citations"]
        self.assertEqual(["V04"], [c["code"] for c in mine])
        self.assertTrue(mine[0]["can_pay"] and mine[0]["can_appeal"])

    def test_citation_without_a_photo_is_refused(self):
        r = self.issue(photo="")
        self.assertIn(r.status, (400, 409))
        self.assertIn("photo", r.data["error"].lower())

    def test_unknown_violation_code_is_400(self):
        self.assertEqual(400, self.issue(code="V99").status)

    def test_pay_a_fine(self):
        cid = self.issue().data["id"]
        r = self.call("POST", f"/api/citations/{cid}/pay", "S001")
        self.assertEqual((200, 300.0), (r.status, r.data["paid"]))
        self.assertEqual("PAID", self.call("GET", "/api/dashboard", "S001").data["citations"][0]["status"])

    def test_other_users_cannot_pay_or_appeal_my_citation(self):
        cid = self.issue().data["id"]
        for action, body in (("pay", {}), ("appeal", {"reason": "x"})):
            with self.subTest(action=action):
                self.assertEqual(404, self.call("POST", f"/api/citations/{cid}/{action}", "S002", body).status)

    def test_appeal_then_admin_decision(self):
        cid = self.issue().data["id"]
        self.assertEqual(400, self.call("POST", f"/api/citations/{cid}/appeal", "S001", {"reason": ""}).status)
        self.assertEqual(201, self.call("POST", f"/api/citations/{cid}/appeal", "S001", {"reason": "My permit was valid"}).status)
        paused = self.call("POST", f"/api/citations/{cid}/pay", "S001")                     # payment is paused while under appeal
        self.assertEqual(400, paused.status)
        self.assertIn("appeal", paused.data["error"])
        appeal = self.call("GET", "/api/appeals", "A001").data["appeals"][0]
        self.assertEqual("PENDING", appeal["decision"])
        self.assertEqual(400, self.call("POST", f"/api/appeals/{appeal['id']}/decide", "A001", {"decision": "maybe"}).status)
        r = self.call("POST", f"/api/appeals/{appeal['id']}/decide", "A001", {"decision": "dismissed"})
        self.assertEqual("DISMISSED", r.data["decision"])
        self.assertEqual("DISMISSED", self.call("GET", "/api/dashboard", "S001").data["citations"][0]["status"])

    def test_a_second_appeal_for_the_same_citation_is_refused(self):
        cid = self.issue().data["id"]
        self.call("POST", f"/api/citations/{cid}/appeal", "S001", {"reason": "one"})
        self.assertEqual(409, self.call("POST", f"/api/citations/{cid}/appeal", "S001", {"reason": "two"}).status)

    def test_appeal_after_14_days_is_refused(self):
        cid = self.issue().data["id"]
        self.clock.advance(days=15)
        self.assertEqual(409, self.call("POST", f"/api/citations/{cid}/appeal", "S001", {"reason": "late"}).status)

    def test_plate_lookup_for_officers(self):
        r = self.call("GET", "/api/plates/cai1111", "P001")                 # lower case is normalised
        self.assertTrue(r.data["found"])
        self.assertFalse(self.call("GET", "/api/plates/NOPE", "P001").data["found"])


class VisitorAndGateTests(ApiTestCase):

    def invite(self, uid="S001", day=None, plate="VIS111"):
        day = day or self.clock.now().date().isoformat()
        return self.call("POST", "/api/passes", uid, {"visitor_name": "Karim", "visitor_phone": "0100", "plate": plate, "visit_date": day})

    def test_student_gets_two_passes_a_day_then_is_refused(self):
        self.assertEqual(201, self.invite().status)
        self.assertEqual(201, self.invite().status)
        third = self.invite()
        self.assertEqual(409, third.status)
        self.assertIn("limit", third.data["error"].lower())

    def test_staff_limit_is_five(self):
        for _ in range(5):
            self.assertEqual(201, self.invite("T001").status)
        self.assertEqual(409, self.invite("T001").status)

    def test_bad_visit_dates_are_rejected(self):
        self.assertEqual(400, self.invite(day="31/01/2027").status)
        self.assertEqual(400, self.invite(day="2020-01-01").status)

    def test_qr_from_the_api_is_accepted_by_the_gate(self):
        pass_id = self.invite().data["id"]
        qr = self.call("GET", f"/api/passes/{pass_id}/qr", "V001")        # the visitor shows the pass
        self.assertEqual(200, qr.status)
        self.assertTrue(0 < qr.data["expires_in"] <= 30)
        gate = self.api.handle("POST", "/api/gate/qr", body={"gate_id": "G-VIS-IN", "token": qr.data["token"]})
        self.assertTrue(gate.data["event"]["granted"])
        self.assertEqual(1, next(l for l in self.api.handle("GET", "/api/occupancy").data["lots"] if l["lot_id"] == "L-VIS-1")["occupancy"])

    def test_qr_is_refused_after_30_seconds(self):
        pass_id = self.invite().data["id"]
        token = self.call("GET", f"/api/passes/{pass_id}/qr", "V001").data["token"]
        self.clock.advance(seconds=31)
        gate = self.api.handle("POST", "/api/gate/qr", body={"gate_id": "G-VIS-IN", "token": token})
        self.assertFalse(gate.data["event"]["granted"])

    def test_cancelled_pass_has_no_qr(self):
        pass_id = self.invite().data["id"]
        self.call("POST", f"/api/passes/{pass_id}/cancel", "S001")
        self.assertEqual(400, self.call("GET", f"/api/passes/{pass_id}/qr", "V001").status)

    def test_other_students_cannot_cancel_or_view_my_pass(self):
        pass_id = self.invite().data["id"]
        self.assertEqual(404, self.call("POST", f"/api/passes/{pass_id}/cancel", "S002").status)
        self.assertEqual(404, self.call("GET", f"/api/passes/{pass_id}/qr", "S002").status)

    def test_plate_gate_grants_a_permit_holder_and_blocks_a_second_entry(self):
        self.buy_permit()
        body = {"gate_id": "G-STU-IN", "plate": "cai1111"}
        self.assertTrue(self.api.handle("POST", "/api/gate/plate", body=body).data["event"]["granted"])
        again = self.api.handle("POST", "/api/gate/plate", body=body).data
        self.assertFalse(again["event"]["granted"])
        self.assertIn("anti-passback", again["event"]["reason"])
        self.assertFalse(again["gate"]["is_open"])

    def test_gate_rejects_unknown_gate_and_blank_plate(self):
        self.assertEqual(404, self.api.handle("POST", "/api/gate/plate", body={"gate_id": "NOPE", "plate": "X"}).status)
        self.assertEqual(400, self.api.handle("POST", "/api/gate/plate", body={"gate_id": "G-STU-IN", "plate": ""}).status)


class RegistrationApiTests(ApiTestCase):

    def sign_up(self, **over):
        body = dict(role="STUDENT", user_id="20261234", name="Nour Adel", email="nour@cu.edu.eg",
                    password="s3cret-pass", group="Computers & AI")
        body.update(over)
        return self.api.handle("POST", "/api/register", body=body)

    def test_sign_up_returns_a_session_so_the_user_is_signed_in_at_once(self):
        r = self.sign_up()
        self.assertEqual(201, r.status, r.data)
        self.assertEqual("STUDENT", r.data["user"]["role"])
        self.assertEqual(200, self.call("GET", "/api/dashboard", token=r.data["token"]).status)

    def test_the_new_user_can_sign_in_later_with_the_same_password(self):
        self.sign_up()
        ok = self.api.handle("POST", "/api/login", body={"user_id": "20261234", "password": "s3cret-pass"})
        bad = self.api.handle("POST", "/api/login", body={"user_id": "20261234", "password": "s3cret-pasS"})
        self.assertEqual((200, 401), (ok.status, bad.status))

    def test_a_new_student_can_do_the_whole_journey(self):
        token = self.sign_up().data["token"]
        self.assertEqual(201, self.call("POST", "/api/vehicle", token=token, body={"plate": "new777"}).status)
        permit = self.call("POST", "/api/permits", token=token, body={"type": "STUDENT_SEMESTER", "zone_id": "Z-STU"})
        self.assertEqual("ACTIVE", permit.data["status"])
        qr = self.call("GET", f"/api/permits/{permit.data['id']}/qr", token=token)
        gate = self.api.handle("POST", "/api/gate/qr", body={"gate_id": "G-STU-IN", "token": qr.data["token"]})
        self.assertTrue(gate.data["event"]["granted"])

    def test_visitors_can_sign_up_and_get_the_visitor_menu_routes(self):
        token = self.sign_up(role="VISITOR", user_id="guest.9", email="g@x.com", group="").data["token"]
        self.assertEqual(403, self.call("GET", "/api/dashboard", token=token).status)

    def test_privileged_roles_are_refused_with_403(self):
        for role in ("ADMIN", "POLICE", "PEO", "FINANCE"):
            with self.subTest(role=role):
                self.assertEqual(403, self.sign_up(role=role, user_id="x" + role).status)

    def test_duplicate_and_invalid_input(self):
        self.assertEqual(409, self.sign_up(user_id="S001").status)
        self.assertEqual(409, self.sign_up(email="mona@cu.edu.eg").status)
        for over in (dict(password="short"), dict(email="nope"), dict(name=""), dict(user_id="a b"), dict(role=5)):
            with self.subTest(over=over):
                self.assertEqual(400, self.sign_up(**over).status)

    def test_sign_up_is_saved_and_does_not_need_a_session(self):
        self.sign_up()
        self.repo.save.assert_called()


class ParkingMapApiTests(ApiTestCase):

    def lot(self, data, lot_id):
        return next(l for z in data["zones"] for l in z["lots"] if l["id"] == lot_id)

    def park(self, uid, plate, zone, ptype="STUDENT_SEMESTER", gate="G-STU-IN"):
        self.buy_permit(uid, zone, ptype)
        self.assertTrue(self.api.handle("POST", "/api/gate/plate", body={"gate_id": gate, "plate": plate}).data["event"]["granted"])

    def test_the_public_map_lists_zones_lots_gates_and_one_slot_per_space(self):
        data = self.api.handle("GET", "/api/map").data
        self.assertEqual(["Z-STU", "Z-STF", "Z-VIS"], [z["id"] for z in data["zones"]])
        stu = self.lot(data, "L-STU-1")
        self.assertEqual(2, len(stu["slots"]))
        self.assertEqual({"free"}, {s["state"] for s in stu["slots"]})
        self.assertEqual({"G-STU-IN": "ENTRY", "G-STU-OUT": "EXIT"}, {g["id"]: g["direction"] for g in stu["gates"]})
        self.assertIsNone(data["me"])

    def test_anonymous_viewers_never_see_plates(self):
        self.park("S001", "CAI1111", "Z-STU")
        stu = self.lot(self.api.handle("GET", "/api/map").data, "L-STU-1")
        self.assertEqual(["busy", "free"], [s["state"] for s in stu["slots"]])
        self.assertNotIn("CAI1111", str(stu))

    def test_a_driver_sees_their_own_car_and_not_other_plates(self):
        self.park("S001", "CAI1111", "Z-STU")
        self.buy_permit("S002", "Z-STU"); self.api.handle("POST", "/api/gate/plate", body={"gate_id": "G-STU-IN", "plate": "CAI2222"})
        data = self.call("GET", "/api/map", "S001").data
        slots = self.lot(data, "L-STU-1")["slots"]
        self.assertEqual([True, False], [s.get("mine", False) for s in slots])
        self.assertNotIn("CAI2222", str(data))
        self.assertEqual({"plate": "CAI1111", "zone_id": "Z-STU", "lot_id": "L-STU-1", "slot": 1}, {k: data["me"][k] for k in ("plate", "zone_id", "lot_id", "slot")})

    def test_a_driver_with_a_permit_but_not_parked_gets_their_zone_and_no_slot(self):
        self.buy_permit("S001", "Z-STU")
        me = self.call("GET", "/api/map", "S001").data["me"]
        self.assertEqual(("Z-STU", None), (me["zone_id"], me["slot"]))

    def test_officers_and_admins_see_plates(self):
        self.park("S001", "CAI1111", "Z-STU")
        for uid in ("P001", "K001", "A001"):
            with self.subTest(uid=uid):
                slot = self.lot(self.call("GET", "/api/map", uid).data, "L-STU-1")["slots"][0]
                self.assertEqual("CAI1111", slot["plate"])

    def test_the_dashboard_says_where_the_car_is(self):
        self.park("S001", "CAI1111", "Z-STU")
        slot = self.call("GET", "/api/dashboard", "S001").data["vehicle"]["slot"]
        self.assertEqual({"lot_id": "L-STU-1", "lot_name": "Student Lot 1", "number": 1}, slot)

    def test_history_shows_my_gate_events_only(self):
        self.park("S001", "CAI1111", "Z-STU")
        self.api.handle("POST", "/api/gate/plate", body={"gate_id": "G-STU-OUT", "plate": "CAI1111"})
        events = self.call("GET", "/api/history", "S001").data["events"]
        self.assertEqual(["EXIT", "ENTRY"], [e["type"] for e in events])
        self.assertEqual(403, self.call("GET", "/api/history", "A001").status)


class PermitQrApiTests(ApiTestCase):

    def test_owner_gets_a_qr_token_that_expires_in_at_most_30_seconds(self):
        pid = self.buy_permit()["id"]
        r = self.call("GET", f"/api/permits/{pid}/qr", "S001")
        self.assertEqual(200, r.status)
        self.assertTrue(0 < r.data["expires_in"] <= 30)
        self.assertEqual("CAI1111", r.data["plate"])

    def test_other_users_and_visitors_cannot_get_it(self):
        pid = self.buy_permit()["id"]
        self.assertEqual(404, self.call("GET", f"/api/permits/{pid}/qr", "S002").status)
        self.assertEqual(403, self.call("GET", f"/api/permits/{pid}/qr", "V001").status)

    def test_no_qr_for_a_pending_or_cancelled_permit(self):
        self.gateway.fail_next()
        self.call("POST", "/api/permits", "S001", {"type": "STUDENT_SEMESTER", "zone_id": "Z-STU"})
        pending = self.call("GET", "/api/dashboard", "S001").data["permits"][0]["id"]
        self.assertEqual(400, self.call("GET", f"/api/permits/{pending}/qr", "S001").status)

    def test_the_gate_accepts_it_once_then_blocks_the_replay(self):
        pid = self.buy_permit()["id"]
        token = self.call("GET", f"/api/permits/{pid}/qr", "S001").data["token"]
        body = {"gate_id": "G-STU-IN", "token": token}
        self.assertTrue(self.api.handle("POST", "/api/gate/qr", body=body).data["event"]["granted"])
        self.assertFalse(self.api.handle("POST", "/api/gate/qr", body=body).data["event"]["granted"])


class OverrideReportAndDemoTests(ApiTestCase):

    def test_override_needs_admin_or_police_and_a_reason(self):
        body = {"gate_id": "G-STU-IN", "reason": "Fire drill"}
        self.assertEqual(403, self.call("POST", "/api/override", "P001", body).status)       # PEO
        self.assertEqual(400, self.call("POST", "/api/override", "K001", {"gate_id": "G-STU-IN", "reason": "  "}).status)
        r = self.call("POST", "/api/override", "K001", body)
        self.assertEqual((200, "OVERRIDE"), (r.status, r.data["type"]))
        self.assertTrue(self.store.gates["G-STU-IN"].is_open)
        self.assertEqual(200, self.call("POST", "/api/override", "A001", body).status)

    def test_override_is_listed_in_the_admin_event_log(self):
        self.call("POST", "/api/override", "K001", {"gate_id": "G-STU-IN", "reason": "Fire drill"})
        events = self.call("GET", "/api/events", "A001").data["events"]
        self.assertEqual("OVERRIDE", events[0]["type"])
        self.assertEqual("Fire drill", events[0]["reason"])

    def test_admin_reports_in_three_formats(self):
        token = self.login("A001")
        js = self.call("GET", "/api/reports/occupancy", token=token)
        self.assertEqual(3, len(js.data["rows"]))
        csv = self.call("GET", "/api/reports/occupancy", token=token, query={"format": "csv"})
        self.assertEqual(("text/csv; charset=utf-8", "occupancy-report.csv"), (csv.content_type, csv.filename))
        self.assertTrue(csv.data.startswith(b"lot_id,"))
        pdf = self.call("GET", "/api/reports/occupancy", token=token, query={"format": "pdf"})
        self.assertEqual("application/pdf", pdf.content_type)
        self.assertTrue(pdf.data.startswith(b"%PDF"))

    def test_report_access_follows_the_role(self):
        self.assertEqual(403, self.call("GET", "/api/reports/revenue", "A001").status)
        self.assertEqual(403, self.call("GET", "/api/reports/citations", "F001").status)
        self.assertEqual(200, self.call("GET", "/api/reports/revenue", "F001").status)

    def test_report_input_validation(self):
        token = self.login("A001")
        for query in ({"format": "xml"}, {"start": "yesterday"}, {"start": "2027-01-02", "end": "2027-01-01"}):
            with self.subTest(query=query):
                self.assertEqual(400, self.call("GET", "/api/reports/citations", token=token, query=query).status)

    def test_revenue_counts_successful_payments_only(self):
        self.buy_permit()                                      # 500 EGP paid
        self.gateway.fail_next()
        self.call("POST", "/api/permits", "T001", {"type": "STAFF_ANNUAL", "zone_id": "Z-STF"})   # failed: not revenue
        today = self.clock.now().date().isoformat()
        r = self.call("GET", "/api/reports/revenue", "F001", query={"start": today, "end": today})
        self.assertEqual(500.0, r.data["rows"][0]["total_revenue"])

    def test_demo_tools_move_the_clock_and_fail_the_next_payment(self):
        before = self.clock.now()
        FakeClockAdvance = self.api.handle("POST", "/api/demo/advance", body={"hours": 48})
        self.assertEqual(200, FakeClockAdvance.status)
        self.assertEqual(before + timedelta(hours=48), self.clock.now())
        self.api.handle("POST", "/api/demo/fail-next")
        self.assertEqual(409, self.call("POST", "/api/permits", "S001", {"type": "STUDENT_SEMESTER", "zone_id": "Z-STU"}).status)

    def test_demo_tools_are_off_unless_the_server_runs_in_demo_mode(self):
        self.api.demo = False
        self.assertEqual(403, self.api.handle("POST", "/api/demo/advance", body={"days": 1}).status)
        self.assertEqual(403, self.api.handle("POST", "/api/demo/fail-next").status)

    def test_demo_clock_cannot_go_backwards(self):
        self.assertEqual(400, self.api.handle("POST", "/api/demo/advance", body={"days": -1}).status)

    def test_48_hour_timeout_runs_on_the_next_request(self):
        token = self.login("S001")
        self.gateway.fail_next()
        self.call("POST", "/api/permits", token=token, body={"type": "STUDENT_SEMESTER", "zone_id": "Z-STU"})
        self.clock.advance(hours=48, seconds=1)
        permits = self.call("GET", "/api/dashboard", token=token).data["permits"]
        self.assertEqual("CANCELLED", permits[0]["status"])


if __name__ == "__main__":
    unittest.main()
