"""
SQLite persistence (Phase 3 requirement: "Data Management").

This module is the ONLY place that knows about SQL. It translates the
in-memory Store <-> a SQLite database file, one table per entity type.
Business classes (Permit, Citation, ...) stay plain Python with no
persistence code in them (separation of concerns) -- SqliteRepository
is responsible for turning them into rows and back.

Users (an IdentityProvider concern) are stored by concrete subclass so
reloading reconstructs the right Student/Staff/Visitor/Admin/Officer.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime

from .enums import (
    AppealDecision, CitationStatus, EventType, GateDirection, OfficerType,
    PassStatus, PaymentStatus, PermitStatus, PermitType, UserType, ViolationCode,
)
from .models import (
    Admin, Appeal, Citation, FinanceOfficer, Gate, Officer, ParkingLot, Payment,
    Permit, Staff, Student, User, Vehicle, Visitor, VisitorPass, Zone, AccessEvent,
)
from .store import Store

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY, kind TEXT, password TEXT, data TEXT
);
CREATE TABLE IF NOT EXISTS vehicles (
    plate_number TEXT PRIMARY KEY, data TEXT
);
CREATE TABLE IF NOT EXISTS zones (
    zone_id TEXT PRIMARY KEY, data TEXT
);
CREATE TABLE IF NOT EXISTS lots (
    lot_id TEXT PRIMARY KEY, data TEXT
);
CREATE TABLE IF NOT EXISTS gates (
    gate_id TEXT PRIMARY KEY, data TEXT
);
CREATE TABLE IF NOT EXISTS permits (
    permit_id TEXT PRIMARY KEY, data TEXT
);
CREATE TABLE IF NOT EXISTS payments (
    payment_id TEXT PRIMARY KEY, data TEXT
);
CREATE TABLE IF NOT EXISTS citations (
    citation_id TEXT PRIMARY KEY, data TEXT
);
CREATE TABLE IF NOT EXISTS appeals (
    appeal_id TEXT PRIMARY KEY, data TEXT
);
CREATE TABLE IF NOT EXISTS visitor_passes (
    pass_id TEXT PRIMARY KEY, data TEXT
);
CREATE TABLE IF NOT EXISTS access_events (
    event_id TEXT PRIMARY KEY, data TEXT
);
"""


def _d(obj):
    """JSON default for date/datetime."""
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    raise TypeError(f"Not serializable: {obj!r}")


class SqliteRepository:
    def __init__(self, db_path: str, check_same_thread: bool = True):
        self.db_path = db_path
        # the web server passes False: its worker threads share one connection, serialised by WebApi's lock
        self.conn = sqlite3.connect(db_path, check_same_thread=check_same_thread)
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ================= SAVE =================
    def save(self, store: Store) -> None:
        c = self.conn.cursor()
        c.execute("DELETE FROM users"); c.execute("DELETE FROM vehicles")
        c.execute("DELETE FROM zones"); c.execute("DELETE FROM lots")
        c.execute("DELETE FROM gates"); c.execute("DELETE FROM permits")
        c.execute("DELETE FROM payments"); c.execute("DELETE FROM citations")
        c.execute("DELETE FROM appeals"); c.execute("DELETE FROM visitor_passes")
        c.execute("DELETE FROM access_events")

        for user_id, (password, user) in store.identity._directory.items():
            kind = type(user).__name__
            data = self._user_to_dict(user)
            c.execute("INSERT INTO users VALUES (?,?,?,?)",
                      (user_id, kind, password, json.dumps(data, default=_d)))

        for v in store.vehicles.values():
            c.execute("INSERT INTO vehicles VALUES (?,?)",
                      (v.plate_number, json.dumps({
                          "plate_number": v.plate_number, "owner_id": v.owner_id,
                          "make": v.make, "model": v.model, "color": v.color,
                      })))

        for z in store.zones.values():
            c.execute("INSERT INTO zones VALUES (?,?)",
                      (z.zone_id, json.dumps({"zone_id": z.zone_id, "name": z.name,
                                               "allowed_type": z.allowed_type.value if z.allowed_type else None})))

        for lot in store.lots.values():
            c.execute("INSERT INTO lots VALUES (?,?)",
                      (lot.lot_id, json.dumps({
                          "lot_id": lot.lot_id, "name": lot.name, "capacity": lot.capacity,
                          "zone_id": lot.zone_id, "entries": lot._entries, "exits": lot._exits,
                      })))

        for gate in store.gates.values():
            c.execute("INSERT INTO gates VALUES (?,?)",
                      (gate.gate_id, json.dumps({
                          "gate_id": gate.gate_id, "lot_id": gate.lot_id,
                          "direction": gate.direction.value, "online": gate.online,
                          "cached_plates": list(gate.cached_plates),
                      })))

        for p in store.permits.values():
            c.execute("INSERT INTO permits VALUES (?,?)", (p.permit_id, json.dumps({
                "permit_id": p.permit_id, "user_id": p.user_id, "plate_number": p.plate_number,
                "type": p.type.value, "zone_id": p.zone_id,
                "start_date": p.start_date.isoformat(), "end_date": p.end_date.isoformat(),
                "requested_at": p.requested_at.isoformat(), "price": p.price,
                "status": p.status.value, "payment_id": p.payment_id,
            })))

        for pay in store.payments.values():
            c.execute("INSERT INTO payments VALUES (?,?)", (pay.payment_id, json.dumps({
                "payment_id": pay.payment_id, "amount": pay.amount, "purpose": pay.purpose,
                "reference_id": pay.reference_id, "status": pay.status.value,
                "gateway_ref": pay.gateway_ref,
                "paid_at": pay.paid_at.isoformat() if pay.paid_at else None,
            })))

        for cit in store.citations.values():
            c.execute("INSERT INTO citations VALUES (?,?)", (cit.citation_id, json.dumps({
                "citation_id": cit.citation_id, "plate_number": cit.plate_number,
                "violation_code": cit.violation_code.value, "issued_at": cit.issued_at.isoformat(),
                "gps_location": cit.gps_location, "photo_urls": cit.photo_urls,
                "officer_id": cit.officer_id, "due_date": cit.due_date.isoformat(),
                "status": cit.status.value, "payment_id": cit.payment_id,
            })))

        for ap in store.appeals.values():
            c.execute("INSERT INTO appeals VALUES (?,?)", (ap.appeal_id, json.dumps({
                "appeal_id": ap.appeal_id, "citation_id": ap.citation_id, "reason": ap.reason,
                "submitted_at": ap.submitted_at.isoformat(), "decision": ap.decision.value,
                "decided_at": ap.decided_at.isoformat() if ap.decided_at else None,
                "decided_by": ap.decided_by,
            })))

        for vp in store.visitor_passes.values():
            c.execute("INSERT INTO visitor_passes VALUES (?,?)", (vp.pass_id, json.dumps({
                "pass_id": vp.pass_id, "host_id": vp.host_id, "visitor_name": vp.visitor_name,
                "visitor_phone": vp.visitor_phone, "plate": vp.plate,
                "visit_date": vp.visit_date.isoformat(), "secret_key": vp.secret_key,
                "status": vp.status.value,
            })))

        for ev in store.access_events:
            c.execute("INSERT INTO access_events VALUES (?,?)", (ev.event_id, json.dumps({
                "event_id": ev.event_id, "gate_id": ev.gate_id, "credential": ev.credential,
                "time": ev.time.isoformat(), "type": ev.type.value, "granted": ev.granted,
                "reason": ev.reason,
            })))

        self.conn.commit()

    @staticmethod
    def _user_to_dict(user: User) -> dict:
        base = {"user_id": user.user_id, "name": user.name, "email": user.email, "phone": user._phone}
        if isinstance(user, Student):
            base["faculty"] = user.faculty
        elif isinstance(user, Staff):
            base["department"] = user.department
        elif isinstance(user, Admin):
            base["department"] = user.department
        elif isinstance(user, Officer):
            base["badge_no"] = user.badge_no
            base["officer_type"] = user.officer_type.value
        return base

    # ================= LOAD =================
    def load(self) -> Store:
        store = Store()
        c = self.conn.cursor()

        for user_id, kind, password, data in c.execute("SELECT * FROM users"):
            d = json.loads(data)
            user = self._dict_to_user(kind, d)
            store.restore_user(user, password)

        for plate, data in c.execute("SELECT * FROM vehicles"):
            d = json.loads(data)
            store.add_vehicle(Vehicle(d["plate_number"], d["owner_id"], d["make"], d["model"], d["color"]))

        from .enums import UserType
        for zone_id, data in c.execute("SELECT * FROM zones"):
            d = json.loads(data)
            at = UserType(d["allowed_type"]) if d["allowed_type"] else None
            store.add_zone(Zone(d["zone_id"], d["name"], at))

        for lot_id, data in c.execute("SELECT * FROM lots"):
            d = json.loads(data)
            lot = ParkingLot(d["lot_id"], d["name"], d["capacity"], d["zone_id"])
            lot._entries, lot._exits = d["entries"], d["exits"]
            store.add_lot(lot)

        for gate_id, data in c.execute("SELECT * FROM gates"):
            d = json.loads(data)
            gate = Gate(d["gate_id"], d["lot_id"], GateDirection(d["direction"]))
            gate.online = d["online"]
            gate.cached_plates = set(d["cached_plates"])
            store.add_gate(gate)

        for permit_id, data in c.execute("SELECT * FROM permits"):
            d = json.loads(data)
            permit = Permit(
                d["permit_id"], d["user_id"], d["plate_number"], PermitType(d["type"]),
                d["zone_id"], date.fromisoformat(d["start_date"]), date.fromisoformat(d["end_date"]),
                datetime.fromisoformat(d["requested_at"]), d["price"],
            )
            permit._status = PermitStatus(d["status"])
            permit.payment_id = d["payment_id"]
            store.add_permit(permit)

        for payment_id, data in c.execute("SELECT * FROM payments"):
            d = json.loads(data)
            pay = Payment(d["payment_id"], d["amount"], d["purpose"], d["reference_id"])
            pay.status = PaymentStatus(d["status"])
            pay.gateway_ref = d["gateway_ref"]
            pay.paid_at = datetime.fromisoformat(d["paid_at"]) if d["paid_at"] else None
            store.add_payment(pay)

        for citation_id, data in c.execute("SELECT * FROM citations"):
            d = json.loads(data)
            cit = Citation(
                d["citation_id"], d["plate_number"], ViolationCode(d["violation_code"]),
                datetime.fromisoformat(d["issued_at"]), d["gps_location"], d["photo_urls"], d["officer_id"],
            )
            cit._status = CitationStatus(d["status"])
            cit.due_date = date.fromisoformat(d["due_date"])
            cit.payment_id = d["payment_id"]
            store.add_citation(cit)

        for appeal_id, data in c.execute("SELECT * FROM appeals"):
            d = json.loads(data)
            ap = Appeal(d["appeal_id"], d["citation_id"], d["reason"], datetime.fromisoformat(d["submitted_at"]))
            ap.decision = AppealDecision(d["decision"])
            ap.decided_at = datetime.fromisoformat(d["decided_at"]) if d["decided_at"] else None
            ap.decided_by = d["decided_by"]
            store.add_appeal(ap)

        for pass_id, data in c.execute("SELECT * FROM visitor_passes"):
            d = json.loads(data)
            vp = VisitorPass(d["pass_id"], d["host_id"], d["visitor_name"], d["visitor_phone"],
                              d["plate"], date.fromisoformat(d["visit_date"]), d["secret_key"])
            vp._status = PassStatus(d["status"])
            store.add_visitor_pass(vp)

        for event_id, data in c.execute("SELECT * FROM access_events"):
            d = json.loads(data)
            store.log_event(AccessEvent(d["event_id"], d["gate_id"], d["credential"],
                                         datetime.fromisoformat(d["time"]), EventType(d["type"]),
                                         d["granted"], d["reason"]))
        return store

    @staticmethod
    def _dict_to_user(kind: str, d: dict) -> User:
        if kind == "Student":
            return Student(d["user_id"], d["name"], d["email"], d.get("faculty", ""), d.get("phone", ""))
        if kind == "Staff":
            return Staff(d["user_id"], d["name"], d["email"], d.get("department", ""), d.get("phone", ""))
        if kind == "Visitor":
            return Visitor(d["user_id"], d["name"], d["email"], d.get("phone", ""))
        if kind == "Admin":
            return Admin(d["user_id"], d["name"], d["email"], d.get("department", "Parking Operations"), d.get("phone", ""))
        if kind == "FinanceOfficer":
            return FinanceOfficer(d["user_id"], d["name"], d["email"], d.get("phone", ""))
        if kind == "Officer":
            return Officer(d["user_id"], d["name"], d["email"], d.get("badge_no", ""),
                            OfficerType(d.get("officer_type", "PEO")), d.get("phone", ""))
        raise ValueError(f"Unknown user kind: {kind}")
