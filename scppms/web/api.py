"""
Web API (part of the View layer in MVC).

This module turns HTTP-shaped requests into calls on the *existing*
controllers and turns the results back into JSON-friendly dicts. It owns
no business rules: every rule (BR-01..BR-14) still lives in the models and
controllers, which is why the CLI and the web UI behave identically.

What it does add, because a network API must not trust the caller the way a
single-user CLI can:
  * sessions (bearer tokens) and a role check on every route,
  * ownership checks (a student can only touch their own permits/citations),
  * input validation and a uniform error shape ``{"error": "..."}``.

`WebApi.handle()` is a pure function of its arguments (no sockets), so the
whole API is unit-testable without starting a server.
"""
from __future__ import annotations

import re
import secrets
import threading
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

from ..app import App
from ..enums import FINE_AMOUNTS, GateDirection, PermitType, Role, ViolationCode
from ..exceptions import DomainError, NotAuthorized, NotFoundError
from ..external import Notifier
from ..controllers.permit_controller import PERMIT_PERIOD_DAYS, PERMIT_PRICES

VIOLATION_TEXT = {
    ViolationCode.V01: "No valid permit",
    ViolationCode.V02: "Wrong zone",
    ViolationCode.V03: "Expired permit (after grace period)",
    ViolationCode.V04: "Disabled or reserved stall",
    ViolationCode.V05: "Over-stay in drop-off area",
    ViolationCode.V06: "Blocking a fire lane or road",
}
MAX_TEXT = 500


class InboxNotifier(Notifier):
    """Notifier that keeps each user's messages so the web UI can show them
    (the CLI's ConsoleNotifier prints them instead). Same interface, so no
    controller changes: Dependency Inversion at work."""

    def __init__(self) -> None:
        self.messages: dict[str, list[str]] = {}

    def send(self, user_id: str, message: str) -> None:
        self.messages.setdefault(user_id, []).append(message)

    def inbox(self, user_id: str, limit: int = 20) -> list[str]:
        return list(reversed(self.messages.get(user_id, [])[-limit:]))


@dataclass
class Reply:
    status: int = 200
    data: Any = None
    content_type: str = "application/json"
    filename: str | None = None          # set for downloads (csv / pdf)


@dataclass
class Ctx:
    user: Any
    params: dict
    query: dict
    body: dict


@dataclass
class Route:
    method: str
    pattern: re.Pattern
    handler: Callable[[Ctx], Any]
    roles: frozenset | None              # None = public, empty = any signed-in user
    writes: bool = True                  # False for POST routes that change nothing in the database (login, logout)


class BadRequest(ValueError):
    pass


class MethodNotAllowed(Exception):
    pass


def _text(body: dict, key: str, required: bool = True, max_len: int = MAX_TEXT) -> str:
    value = body.get(key, "")
    if not isinstance(value, str):
        raise BadRequest(f"'{key}' must be text")
    value = value.strip()
    if required and not value:
        raise BadRequest(f"'{key}' is required")
    if len(value) > max_len:
        raise BadRequest(f"'{key}' is too long (max {max_len} characters)")
    return value


def _plate(value: str) -> str:
    return value.strip().upper()


def _date(value: str, label: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise BadRequest(f"{label} must be a date like 2026-01-31") from None


def _enum(enum_cls, value: str, label: str):
    try:
        return enum_cls(str(value).upper())
    except ValueError:
        raise BadRequest(f"Unknown {label}: {value}") from None


class WebApi:
    def __init__(self, app: App, repo, inbox: InboxNotifier, demo: bool = False):
        self.app = app
        self.repo = repo
        self.inbox = inbox
        self.demo = demo
        self.sessions: dict[str, str] = {}      # token -> user_id
        self._lock = threading.RLock()          # one request at a time: the domain model and SQLite are not thread-safe
        self._routes: list[Route] = []
        self._register_routes()

    # ------------------------------------------------------------ routing
    def _route(self, method: str, path: str, handler, roles: set | None = (), writes: bool = True):
        regex = re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", path) + "$")
        self._routes.append(Route(method, regex, handler, None if roles is None else frozenset(roles), writes))

    def handle(self, method: str, path: str, query: dict | None = None,
               body: dict | None = None, token: str | None = None) -> Reply:
        with self._lock:
            ctl = {"writes": False}
            reply = self._dispatch(method, path, query or {}, body or {}, token, ctl)
            # Save after every write attempt, even a refused one: a declined payment leaves a
            # Pending permit behind. Requests turned away at the door wrote nothing, so they never get here.
            if ctl["writes"]:
                self.repo.save(self.app.store)
            return reply

    def _dispatch(self, method, path, query, body, token, ctl) -> Reply:
        try:
            route, params = self._match(method, path)
            user = self._user_for(token)
            if route.roles is not None:
                if user is None:
                    return Reply(401, {"error": "Please sign in first"})
                if route.roles and user.get_role() not in route.roles:
                    return Reply(403, {"error": "Your role cannot do this"})
            ctl["writes"] = method != "GET" and route.writes
            self.app.run_periodic_sweeps()            # BR-04 / BR-10 / BR-12, same as the CLI loop
            result = route.handler(Ctx(user, params, query, body))
            return result if isinstance(result, Reply) else Reply(200, result)
        except MethodNotAllowed:
            return Reply(405, {"error": "Method not allowed"})
        except LookupError as e:                       # unknown route, or KeyError from a lookup
            return Reply(404, {"error": str(e.args[0]) if e.args else "Not found"})
        except NotFoundError as e:
            return Reply(404, {"error": str(e)})
        except NotAuthorized as e:
            return Reply(403, {"error": str(e)})
        except DomainError as e:                       # a business rule said no
            return Reply(409, {"error": str(e)})
        except ValueError as e:                        # includes BadRequest
            return Reply(400, {"error": str(e)})

    def _match(self, method: str, path: str):
        path_known = False
        for r in self._routes:
            m = r.pattern.match(path)
            if m:
                path_known = True
                if r.method == method:
                    return r, m.groupdict()
        if path_known:
            raise MethodNotAllowed()
        raise LookupError("Unknown endpoint")

    def _user_for(self, token: str | None):
        uid = self.sessions.get(token or "")
        return self.app.store.get_user(uid) if uid else None

    # ------------------------------------------------------------ helpers
    def _find(self, mapping: dict, key: str, label: str):
        if key not in mapping:
            raise NotFoundError(f"{label} not found")
        return mapping[key]

    def _own_permit(self, user, permit_id: str):
        permit = self._find(self.app.store.permits, permit_id, "Permit")
        if permit.user_id != user.user_id:
            raise NotFoundError("Permit not found")        # do not reveal that it exists
        return permit

    def _own_citation(self, user, citation_id: str):
        citation = self._find(self.app.store.citations, citation_id, "Citation")
        vehicle = self.app.store.get_vehicle(citation.plate_number)
        if vehicle is None or vehicle.owner_id != user.user_id:
            raise NotFoundError("Citation not found")
        return citation

    def _now(self):
        return self.app.clock.now()

    # ------------------------------------------------------------ serializers
    def _permit(self, p) -> dict:
        now = self._now()
        renewable = True
        try:
            p.check_renewable(now)
        except DomainError:
            renewable = False
        zone = self.app.store.zones.get(p.zone_id)
        return {
            "id": p.permit_id, "type": p.type.value, "status": p.status.value,
            "zone_id": p.zone_id, "zone_name": zone.name if zone else p.zone_id,
            "plate": p.plate_number, "price": p.price,
            "start_date": p.start_date.isoformat(), "end_date": p.end_date.isoformat(),
            "days_left": p.days_left(now), "renewable": renewable,
            "can_cancel": p.status.value in ("ACTIVE", "PENDING_PAYMENT"),
            "can_retry_payment": p.status.value == "PENDING_PAYMENT",
        }

    def _citation(self, c) -> dict:
        appeal = self.app.store.appeal_for_citation(c.citation_id)
        now = self._now()
        return {
            "id": c.citation_id, "plate": c.plate_number, "code": c.violation_code.value,
            "description": VIOLATION_TEXT[c.violation_code], "fine": c.fine_amount,
            "status": c.status.value, "issued_at": c.issued_at.isoformat(timespec="minutes"),
            "due_date": c.due_date.isoformat(), "gps": c.gps_location, "photos": list(c.photo_urls),
            "can_appeal": appeal is None and c.can_appeal(now),
            "can_pay": c.status.value in ("ISSUED", "OVERDUE"),
            "appeal": None if appeal is None else {
                "id": appeal.appeal_id, "reason": appeal.reason, "decision": appeal.decision.value},
        }

    def _pass(self, vp) -> dict:
        return {"id": vp.pass_id, "visitor_name": vp.visitor_name, "visitor_phone": vp.visitor_phone,
                "plate": vp.plate, "visit_date": vp.visit_date.isoformat(), "status": vp.status.value}

    def _event(self, e) -> dict:
        return {"id": e.event_id, "gate_id": e.gate_id, "credential": e.credential,
                "time": e.time.isoformat(timespec="seconds"), "type": e.type.value,
                "granted": e.granted, "reason": e.reason, "summary": e.get_summary()}

    def _gate(self, g) -> dict:
        lot = self.app.store.lots[g.lot_id]
        return {"id": g.gate_id, "lot_id": g.lot_id, "lot_name": lot.name,
                "direction": g.direction.value, "is_open": g.is_open, "last_reason": g.last_reason}

    def _slot_dict(self, plate: str):
        where = self.app.access.slot_of(plate)
        if where is None:
            return None
        return {"lot_id": where[0], "lot_name": self.app.store.lots[where[0]].name, "number": where[1]}

    def _user_dict(self, u) -> dict:
        return {"id": u.user_id, "name": u.name, "email": u.email, "role": u.get_role().value}

    # ------------------------------------------------------------ routes
    def _register_routes(self) -> None:
        R = Role
        both, officers = {R.STUDENT, R.STAFF}, {R.PEO, R.POLICE}
        r = self._route
        r("POST", "/api/login", self.login, None, writes=False)
        r("POST", "/api/logout", self.logout, writes=False)
        r("GET", "/api/meta", self.meta, None)
        r("GET", "/api/occupancy", self.occupancy, None)
        r("GET", "/api/me", self.me)
        r("POST", "/api/register", self.register, None)
        r("GET", "/api/map", self.parking_map, None)
        r("GET", "/api/history", self.history, both)
        r("GET", "/api/permits/{id}/qr", self.permit_qr, both)
        # students / staff
        r("GET", "/api/dashboard", self.dashboard, both)
        r("POST", "/api/vehicle", self.register_vehicle, both)
        r("POST", "/api/permits", self.apply_permit, both)
        r("POST", "/api/permits/{id}/renew", self.renew_permit, both)
        r("POST", "/api/permits/{id}/cancel", self.cancel_permit, both)
        r("POST", "/api/permits/{id}/retry-payment", self.retry_payment, both)
        r("POST", "/api/citations/{id}/pay", self.pay_citation, both)
        r("POST", "/api/citations/{id}/appeal", self.appeal_citation, both)
        r("POST", "/api/passes", self.request_pass, both)
        r("POST", "/api/passes/{id}/cancel", self.cancel_pass, both)
        # visitor
        r("GET", "/api/passes/{id}/qr", self.pass_qr, both | {R.VISITOR})
        # officers
        r("GET", "/api/plates/{plate}", self.lookup_plate, officers)
        r("POST", "/api/citations", self.issue_citation, officers)
        # admin
        r("GET", "/api/appeals", self.list_appeals, {R.ADMIN})
        r("POST", "/api/appeals/{id}/decide", self.decide_appeal, {R.ADMIN})
        r("GET", "/api/events", self.events, {R.ADMIN})
        r("GET", "/api/reports/{kind}", self.report, {R.ADMIN, R.FINANCE})
        r("POST", "/api/override", self.override, {R.ADMIN, R.POLICE})
        # gate hardware simulator (no sign-in: it stands in for the ALPR / scanner)
        r("GET", "/api/gates", self.gates, None)
        r("POST", "/api/gate/plate", self.gate_plate, None)
        r("POST", "/api/gate/qr", self.gate_qr, None)
        # demo helpers (only answer when the server runs with --demo)
        r("POST", "/api/demo/advance", self.demo_advance, None)
        r("POST", "/api/demo/fail-next", self.demo_fail_next, None)

    # ---- session
    def login(self, c: Ctx):
        uid = _text(c.body, "user_id", max_len=40)
        user = self.app.store.identity.authenticate(uid, _text(c.body, "password", max_len=80))
        if user is None:
            return Reply(401, {"error": "Wrong user ID or password"})
        token = secrets.token_urlsafe(24)
        self.sessions[token] = user.user_id
        return {"token": token, "user": self._user_dict(user)}

    def register(self, c: Ctx):
        """Self-service sign-up (Student / Staff / Visitor only). Signs the new user in at once."""
        b = c.body
        user = self.app.accounts.register_account(
            _text(b, "role", max_len=20), _text(b, "user_id", max_len=40), _text(b, "name", max_len=80),
            _text(b, "email", max_len=120), _text(b, "password", max_len=80),
            _text(b, "group", required=False, max_len=80))
        token = secrets.token_urlsafe(24)
        self.sessions[token] = user.user_id
        return Reply(201, {"token": token, "user": self._user_dict(user)})

    def logout(self, c: Ctx):
        self.sessions = {t: u for t, u in self.sessions.items() if u != c.user.user_id}
        return {"ok": True}

    def me(self, c: Ctx):
        return {"user": self._user_dict(c.user), "notifications": self.inbox.inbox(c.user.user_id)}

    def meta(self, c: Ctx):
        store = self.app.store
        return {
            "demo": self.demo, "now": self._now().isoformat(timespec="seconds"),
            "zones": [{"id": z.zone_id, "name": z.name, "for": z.allowed_type.value} for z in store.zones.values()],
            "permit_types": [{"type": t.value, "price": PERMIT_PRICES[t], "days": PERMIT_PERIOD_DAYS[t]}
                             for t in PermitType if t != PermitType.VISITOR_DAY],
            "violations": [{"code": v.value, "text": VIOLATION_TEXT[v], "fine": FINE_AMOUNTS[v]} for v in ViolationCode],
        }

    def occupancy(self, c: Ctx):
        return {"lots": self.app.reports.occupancy_report()}

    # ---- parking map
    def parking_map(self, c: Ctx):
        """Zones -> lots -> slots (+ gates), with live occupancy. Plates are private: only parking
        officers and admins see them; a driver sees just their own car marked `mine`."""
        store, access = self.app.store, self.app.access
        user = c.user
        sees_plates = user is not None and user.get_role() in {Role.PEO, Role.POLICE, Role.ADMIN}
        me = self._map_me(user)
        mine = (me or {}).get("plate")
        zones = []
        for zone in store.zones.values():
            lots = []
            for lot in (l for l in store.lots.values() if l.zone_id == zone.zone_id):
                taken = access.slot_occupancy(lot.lot_id)
                slots = []
                for n in range(1, lot.capacity + 1):
                    slot = {"number": n, "state": "busy" if n in taken else "free"}
                    if n in taken and taken[n] == mine:
                        slot["mine"] = True
                    if n in taken and sees_plates:
                        slot["plate"] = taken[n]
                    slots.append(slot)
                lots.append({"id": lot.lot_id, "name": lot.name, "capacity": lot.capacity,
                             "occupied": lot.get_occupancy(), "free": lot.get_free_spaces(), "full": lot.is_full(),
                             "slots": slots,
                             "gates": [{"id": g.gate_id, "direction": g.direction.value} for g in lot.gates]})
            zones.append({"id": zone.zone_id, "name": zone.name, "for": zone.allowed_type.value, "lots": lots})
        return {"zones": zones, "me": me}

    def _map_me(self, user):
        """Where the signed-in driver should park, and where their car is now."""
        if user is None or user.get_role() not in {Role.STUDENT, Role.STAFF}:
            return None
        store = self.app.store
        vehicle = store.vehicle_for_user(user.user_id)
        if vehicle is None:
            return {"plate": None, "zone_id": None, "lot_id": None, "slot": None}
        active = next((p for p in reversed(vehicle.permits) if p.status.value == "ACTIVE"), None)
        where = self.app.access.slot_of(vehicle.plate_number)
        return {"plate": vehicle.plate_number, "zone_id": active.zone_id if active else None,
                "lot_id": where[0] if where else None, "slot": where[1] if where else None}

    def history(self, c: Ctx):
        vehicle = self.app.store.vehicle_for_user(c.user.user_id)
        events = self.app.access.history_for_plate(vehicle.plate_number, 30) if vehicle else []
        return {"events": [self._event(e) for e in events]}

    def permit_qr(self, c: Ctx):
        permit = self._own_permit(c.user, c.params["id"])
        now = self._now()
        token = self.app.access.issue_permit_qr(permit.permit_id)      # ValueError (400) unless ACTIVE
        return {"token": token, "expires_in": 30 - int(now.timestamp()) % 30,
                "plate": permit.plate_number, "permit": self._permit(permit)}

    # ---- student / staff
    def dashboard(self, c: Ctx):
        store, uid = self.app.store, c.user.user_id
        vehicle = store.vehicle_for_user(uid)
        today = self._now().date()
        passes = [p for p in store.visitor_passes.values() if p.host_id == uid]
        return {
            "vehicle": None if vehicle is None else {
                "plate": vehicle.plate_number, "make": vehicle.make, "model": vehicle.model,
                "color": vehicle.color, "tow_eligible": vehicle.is_tow_eligible(),
                "overdue_citations": vehicle.count_overdue_citations(),
                "slot": self._slot_dict(vehicle.plate_number)},
            "permits": [self._permit(p) for p in reversed(vehicle.permits)] if vehicle else [],
            "citations": [self._citation(x) for x in reversed(vehicle.citations)] if vehicle else [],
            "passes": [self._pass(p) for p in sorted(passes, key=lambda p: p.visit_date, reverse=True)],
            "pass_limit": c.user.get_daily_pass_limit(),
            "today": today.isoformat(),
            "notifications": self.inbox.inbox(uid),
        }

    def register_vehicle(self, c: Ctx):
        v = self.app.vehicles.register_vehicle(
            c.user.user_id, _text(c.body, "plate", max_len=15), _text(c.body, "make", False, 40),
            _text(c.body, "model", False, 40), _text(c.body, "color", False, 30))
        return Reply(201, {"plate": v.plate_number})

    def apply_permit(self, c: Ctx):
        ptype = _enum(PermitType, _text(c.body, "type", max_len=30), "permit type")
        permit = self.app.permits.apply_for_permit(c.user.user_id, ptype, _text(c.body, "zone_id", max_len=30))
        return Reply(201, self._permit(permit))

    def renew_permit(self, c: Ctx):
        self._own_permit(c.user, c.params["id"])
        return self._permit(self.app.permits.renew_permit(c.params["id"]))

    def cancel_permit(self, c: Ctx):
        self._own_permit(c.user, c.params["id"])
        return self._permit(self.app.permits.cancel_permit(c.params["id"]))

    def retry_payment(self, c: Ctx):
        self._own_permit(c.user, c.params["id"])
        return self._permit(self.app.permits.retry_payment(c.params["id"]))

    def pay_citation(self, c: Ctx):
        self._own_citation(c.user, c.params["id"])
        payment = self.app.citations.pay_fine(c.params["id"])
        return {"paid": payment.amount}

    def appeal_citation(self, c: Ctx):
        self._own_citation(c.user, c.params["id"])
        appeal = self.app.citations.submit_appeal(c.params["id"], _text(c.body, "reason"))
        return Reply(201, {"appeal_id": appeal.appeal_id})

    def request_pass(self, c: Ctx):
        vp = self.app.visitor_passes.request_pass(
            c.user.user_id, _text(c.body, "visitor_name", max_len=80), _text(c.body, "visitor_phone", max_len=30),
            _plate(_text(c.body, "plate", max_len=15)), _date(_text(c.body, "visit_date", max_len=10), "Visit date"))
        return Reply(201, self._pass(vp))

    def cancel_pass(self, c: Ctx):
        vp = self._find(self.app.store.visitor_passes, c.params["id"], "Visitor pass")
        if vp.host_id != c.user.user_id:
            raise NotFoundError("Visitor pass not found")
        return self._pass(self.app.visitor_passes.cancel_pass(vp.pass_id))

    # ---- visitor
    def pass_qr(self, c: Ctx):
        vp = self._find(self.app.store.visitor_passes, c.params["id"], "Visitor pass")
        if c.user.get_role() != Role.VISITOR and vp.host_id != c.user.user_id:
            raise NotFoundError("Visitor pass not found")
        if vp.status.value != "APPROVED":
            raise BadRequest(f"This pass is {vp.status.value.lower()}, so it has no QR code")
        now = self._now()
        return {"token": vp.generate_qr(now), "expires_in": 30 - int(now.timestamp()) % 30,
                "visit_date": vp.visit_date.isoformat(), "pass": self._pass(vp)}

    # ---- officers
    def lookup_plate(self, c: Ctx):
        return self.app.access.look_up_plate(_plate(c.params["plate"]))

    def issue_citation(self, c: Ctx):
        photo = _text(c.body, "photo", required=False, max_len=200)
        citation = self.app.citations.issue_citation(
            _plate(_text(c.body, "plate", max_len=15)), _enum(ViolationCode, _text(c.body, "code", max_len=5), "violation code"),
            _text(c.body, "gps", max_len=100), [photo] if photo else [], c.user.user_id)
        return Reply(201, self._citation(citation))

    # ---- admin / finance
    def list_appeals(self, c: Ctx):
        out = []
        for a in self.app.store.appeals.values():
            ci = self.app.store.citations[a.citation_id]
            out.append({"id": a.appeal_id, "reason": a.reason, "decision": a.decision.value,
                        "submitted_at": a.submitted_at.isoformat(timespec="minutes"),
                        "citation": self._citation(ci)})
        out.sort(key=lambda x: (x["decision"] != "PENDING", x["submitted_at"]))
        return {"appeals": out}

    def decide_appeal(self, c: Ctx):
        appeal = self._find(self.app.store.appeals, c.params["id"], "Appeal")
        verdict = _text(c.body, "decision", max_len=10).lower()
        if verdict not in ("upheld", "dismissed"):
            raise BadRequest("decision must be 'upheld' or 'dismissed'")
        self.app.citations.decide_appeal(appeal.appeal_id, verdict == "upheld", c.user.user_id)
        return {"decision": verdict.upper()}

    def events(self, c: Ctx):
        limit = min(int(c.query.get("limit", 50) or 50), 200)
        return {"events": [self._event(e) for e in reversed(self.app.store.access_events[-limit:])]}

    def report(self, c: Ctx):
        kind, role = c.params["kind"], c.user.get_role()
        allowed = {"occupancy", "permits", "citations"} if role == Role.ADMIN else {"revenue"}
        if kind not in allowed:
            raise NotAuthorized("Your role cannot open this report")
        today = self._now().date()
        start = _date(c.query.get("start") or (today - timedelta(days=30)).isoformat(), "Start date")
        end = _date(c.query.get("end") or today.isoformat(), "End date")
        if start > end:
            raise BadRequest("Start date must not be after the end date")
        reports = self.app.reports
        if kind == "occupancy":
            rows, title = reports.occupancy_report(), "Occupancy report"
        elif kind == "permits":
            rows, title = reports.permits_report(start, end), f"Permits report {start} to {end}"
        elif kind == "citations":
            rows, title = reports.citations_report(start, end), f"Citations report {start} to {end}"
        else:
            rows, title = [reports.revenue_report(start, end)], f"Revenue report {start} to {end}"
        fmt = (c.query.get("format") or "json").lower()
        if fmt == "json":
            return {"title": title, "rows": rows}
        if fmt == "csv":
            return Reply(200, reports.export_csv(rows).encode("utf-8"), "text/csv; charset=utf-8", f"{kind}-report.csv")
        if fmt == "pdf":
            return Reply(200, reports.export_pdf(title, rows), "application/pdf", f"{kind}-report.pdf")
        raise BadRequest("format must be json, csv or pdf")

    def override(self, c: Ctx):
        event = self.app.access.override(_text(c.body, "gate_id", max_len=30), c.user.user_id, _text(c.body, "reason"))
        return self._event(event)

    # ---- gate simulator
    def gates(self, c: Ctx):
        events = self.app.store.access_events[-8:]
        return {"gates": [self._gate(g) for g in self.app.store.gates.values()],
                "recent": [self._event(e) for e in reversed(events)]}

    def _gate_id(self, c: Ctx) -> str:
        gid = _text(c.body, "gate_id", max_len=30)
        if gid not in self.app.store.gates:
            raise NotFoundError("Unknown gate")
        return gid

    def gate_plate(self, c: Ctx):
        gid = self._gate_id(c)
        event = self.app.access.check_plate(_plate(_text(c.body, "plate", max_len=15)), gid)
        return {"event": self._event(event), "gate": self._gate(self.app.store.gates[gid])}

    def gate_qr(self, c: Ctx):
        gid = self._gate_id(c)
        event = self.app.access.check_qr(_text(c.body, "token", max_len=200), gid)
        return {"event": self._event(event), "gate": self._gate(self.app.store.gates[gid])}

    # ---- demo helpers
    def _require_demo(self):
        if not self.demo:
            raise NotAuthorized("Demo tools are off. Start the server with --demo to use them")

    def demo_advance(self, c: Ctx):
        self._require_demo()
        parts = {}
        for key in ("days", "hours", "seconds"):
            try:
                parts[key] = int(c.body.get(key, 0) or 0)
            except (TypeError, ValueError):
                raise BadRequest(f"{key} must be a whole number") from None
        if any(v < 0 or v > 3650 * 24 * 3600 for v in parts.values()):
            raise BadRequest("Time can only move forward, by a sensible amount")
        self.app.clock.advance(**parts)
        return {"now": self._now().isoformat(timespec="seconds")}

    def demo_fail_next(self, c: Ctx):
        self._require_demo()
        self.app.gateway.fail_next()
        return {"ok": True}
