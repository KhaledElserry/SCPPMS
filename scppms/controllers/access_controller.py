"""
AccessController - the "control" class from the Class Diagram.
Implements UC-02 (Enter Lot by Plate / FR7) and UC-07 (Enter Lot by QR / FR11).
Matches SD2, SD5 and AD2.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

from ..clock import Clock
from ..enums import EventType, GateDirection, Role
from ..exceptions import NotAuthorized
from ..models import AccessEvent, Gate, VisitorPass
from ..models.visitor_pass import QR_WINDOW_SECONDS
from ..store import Store

OVERRIDE_ROLES = {Role.ADMIN, Role.POLICE}  # BR-14


class AccessController:
    def __init__(self, store: Store, clock: Clock, qr_key: bytes | None = None):
        self.store = store
        self.clock = clock
        # Key that signs permit QR codes. A fresh random key per process is enough: a code lives 30 s.
        self._qr_key = qr_key or secrets.token_bytes(32)

    # ---------------- UC-02: plate-based entry (FR7) ----------------
    def check_plate(self, plate_number: str, gate_id: str) -> AccessEvent:
        now = self.clock.now()
        gate = self.store.gates[gate_id]
        lot = self.store.lots[gate.lot_id]

        if gate.direction == GateDirection.EXIT:
            return self._record_exit(plate_number, gate, lot, now)

        vehicle = self.store.get_vehicle(plate_number)
        permit = vehicle.get_active_permit() if vehicle else None

        if permit is None or not permit.is_valid_for(lot.zone_id, now):
            reason = "No valid permit" if permit is None else "Wrong zone or expired"
            return self._deny(plate_number, gate, now, reason)
        if lot.is_full():
            return self._deny(plate_number, gate, now, "Lot full")
        if self._is_inside(plate_number):
            return self._deny(plate_number, gate, now, "Already inside (anti-passback)")

        lot.record_entry()
        gate.open()
        event = AccessEvent(None, gate_id, plate_number, now, EventType.ENTRY, granted=True)
        self.store.log_event(event)
        return event

    def _is_inside(self, plate_number: str) -> bool:
        """BR-08 anti-passback, derived from the audit log (NFR7) instead of
        a private dict: the log is persisted, so the rule survives a restart."""
        for event in reversed(self.store.access_events):
            if event.credential == plate_number and event.granted and event.type in (EventType.ENTRY, EventType.EXIT):
                return event.type == EventType.ENTRY
        return False

    def _record_exit(self, plate_number: str, gate: Gate, lot, now) -> AccessEvent:
        lot.record_exit()
        gate.open()
        event = AccessEvent(None, gate.gate_id, plate_number, now, EventType.EXIT, granted=True)
        self.store.log_event(event)
        return event

    def _deny(self, credential: str, gate: Gate, now, reason: str) -> AccessEvent:
        gate.keep_closed(reason)
        event = AccessEvent(None, gate.gate_id, credential, now, EventType.ENTRY, granted=False, reason=reason)
        self.store.log_event(event)
        return event

    # ---------------- UC-07: QR-based entry (FR11) ----------------
    def check_qr(self, token: str, gate_id: str) -> AccessEvent:
        now = self.clock.now()
        gate = self.store.gates[gate_id]
        lot = self.store.lots[gate.lot_id]

        vp = self._find_pass_by_token(token)
        permit = self.store.permits.get(token.split(".")[0]) if vp is None and isinstance(token, str) else None
        credential = vp.pass_id if vp else (permit.plate_number if permit else token)

        if gate.direction == GateDirection.EXIT:
            return self._deny(credential, gate, now, "QR codes are for entry gates")
        if permit is not None:
            return self._check_permit_qr(token, permit, gate, lot, now)

        if vp is None or not vp.validate_qr(token, now):
            return self._deny(credential, gate, now, "Invalid or expired QR code")
        if lot.is_full():
            return self._deny(credential, gate, now, "Lot full")

        lot.record_entry()
        gate.open()
        vp.mark_used()
        event = AccessEvent(None, gate_id, vp.plate, now, EventType.ENTRY, granted=True)
        self.store.log_event(event)
        return event

    # ---------------- permit QR (holder shows a code that changes every 30 s) ----------------
    def _sign(self, permit_id: str, bucket: int) -> str:
        return hmac.new(self._qr_key, f"{permit_id}:{bucket}".encode(), hashlib.sha256).hexdigest()[:16]

    def issue_permit_qr(self, permit_id: str) -> str:
        permit = self.store.get_permit(permit_id)
        if permit is None or permit.status.value != "ACTIVE":
            raise ValueError("Only an active permit has a QR code")
        bucket = int(self.clock.now().timestamp()) // QR_WINDOW_SECONDS
        return f"{permit_id}.{bucket}.{self._sign(permit_id, bucket)}"

    def _check_permit_qr(self, token: str, permit, gate: Gate, lot, now) -> AccessEvent:
        plate = permit.plate_number
        try:
            permit_id, bucket_text, sig = token.split(".")
            bucket = int(bucket_text)
        except ValueError:
            return self._deny(plate, gate, now, "Invalid or expired QR code")
        fresh = bucket == int(now.timestamp()) // QR_WINDOW_SECONDS
        if permit_id != permit.permit_id or not fresh or not hmac.compare_digest(sig, self._sign(permit_id, bucket)):
            return self._deny(plate, gate, now, "Invalid or expired QR code")
        if not permit.is_valid_for(lot.zone_id, now):
            return self._deny(plate, gate, now, "Wrong zone or expired")
        if lot.is_full():
            return self._deny(plate, gate, now, "Lot full")
        if self._is_inside(plate):
            return self._deny(plate, gate, now, "Already inside (anti-passback)")
        lot.record_entry()
        gate.open()
        event = AccessEvent(None, gate.gate_id, plate, now, EventType.ENTRY, granted=True)
        self.store.log_event(event)
        return event

    def _find_pass_by_token(self, token: str) -> VisitorPass | None:
        pass_id = token.split(".")[0] if "." in token else token
        return self.store.visitor_passes.get(pass_id)

    # ---------------- FR15: emergency override ----------------
    def override(self, gate_id: str, by_user_id: str, reason: str) -> AccessEvent:
        """BR-14: only Admins and Campus Police may override; a reason is
        mandatory; every override is logged (AccessEvent, NFR7)."""
        user = self.store.get_user(by_user_id)
        if user is None or user.get_role() not in OVERRIDE_ROLES:
            raise NotAuthorized("Only an Admin or Campus Police officer can override a gate (BR-14)")
        if not reason or not reason.strip():
            raise ValueError("An override reason is required (BR-14)")
        if gate_id not in self.store.gates:
            raise ValueError(f"Unknown gate {gate_id}")
        now = self.clock.now()
        self.store.gates[gate_id].open()
        event = AccessEvent(None, gate_id, by_user_id, now, EventType.OVERRIDE, granted=True, reason=reason)
        self.store.log_event(event)
        return event

    # ---------------- parking slots (derived from the log, like anti-passback) ----------------
    def slot_occupancy(self, lot_id: str) -> dict[int, str]:
        """slot number -> plate, by replaying the lot's granted entries and exits.
        A car takes the lowest free slot; leaving frees it. Nothing extra is stored,
        so the map survives a restart."""
        capacity = self.store.lots[lot_id].capacity
        slots: dict[int, str] = {}
        for event in self.store.access_events:
            gate = self.store.gates.get(event.gate_id)
            if gate is None or gate.lot_id != lot_id or not event.granted:
                continue
            if event.type == EventType.ENTRY:
                if event.credential in slots.values():
                    continue
                free = next((n for n in range(1, capacity + 1) if n not in slots), None)
                if free is not None:
                    slots[free] = event.credential
            elif event.type == EventType.EXIT:
                for number, plate in list(slots.items()):
                    if plate == event.credential:
                        del slots[number]
        return slots

    def slot_of(self, plate_number: str) -> tuple[str, int] | None:
        for lot_id in self.store.lots:
            for number, plate in self.slot_occupancy(lot_id).items():
                if plate == plate_number:
                    return lot_id, number
        return None

    def history_for_plate(self, plate_number: str, limit: int = 20) -> list[AccessEvent]:
        """Gate events for one plate, newest first (granted and denied)."""
        events = [e for e in self.store.access_events if e.credential == plate_number
                  and e.type in (EventType.ENTRY, EventType.EXIT)]
        return list(reversed(events))[:limit]

    # ---------------- FR12: plate lookup ----------------
    def look_up_plate(self, plate_number: str) -> dict:
        vehicle = self.store.get_vehicle(plate_number)
        if vehicle is None:
            return {"plate": plate_number, "found": False}
        # show the Active permit; otherwise the most recent one, so a Suspended
        # permit is reported as SUSPENDED rather than as "no permit"
        permit = vehicle.get_active_permit() or (vehicle.permits[-1] if vehicle.permits else None)
        return {
            "plate": plate_number,
            "found": True,
            "permit_status": permit.status.value if permit else "NONE",
            "zone": permit.zone_id if permit else None,
            "end_date": permit.end_date.isoformat() if permit else None,
            "open_citations": [c.citation_id for c in vehicle.citations if c.status.value in ("ISSUED", "OVERDUE", "UNDER_APPEAL")],
            "tow_eligible": vehicle.is_tow_eligible(),
        }
