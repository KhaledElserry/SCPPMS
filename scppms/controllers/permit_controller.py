"""
PermitController - implements UC-01 (Apply for Permit), FR3, FR9, BR-01..BR-05.
Matches SD1 "Apply for Permit & Pay" and AD1.
"""
from __future__ import annotations

from datetime import timedelta

from ..clock import Clock
from ..enums import PermitStatus, PermitType
from ..exceptions import (
    NoVehicleRegistered, PaymentFailed, PermitAlreadyActive, PermitTypeNotAllowed,
    ZoneNotAllowed,
)
from ..external import Notifier, PaymentGateway
from ..models import Payment, Permit
from ..store import Store

# BR-02: price list and validity period per permit type
PERMIT_PRICES: dict[PermitType, float] = {
    PermitType.STUDENT_SEMESTER: 500.0,
    PermitType.STUDENT_DAILY: 20.0,
    PermitType.STAFF_ANNUAL: 1500.0,
    PermitType.VISITOR_DAY: 0.0,
}
PERMIT_PERIOD_DAYS: dict[PermitType, int] = {
    PermitType.STUDENT_SEMESTER: 120,
    PermitType.STUDENT_DAILY: 1,
    PermitType.STAFF_ANNUAL: 365,
    PermitType.VISITOR_DAY: 1,
}
# BR-02: which permit types each role may apply for
ALLOWED_TYPES_BY_ROLE = {
    "STUDENT": {PermitType.STUDENT_SEMESTER, PermitType.STUDENT_DAILY},
    "STAFF": {PermitType.STAFF_ANNUAL},
}


class PermitController:
    def __init__(self, store: Store, clock: Clock, gateway: PaymentGateway, notifier: Notifier):
        self.store = store
        self.clock = clock
        self.gateway = gateway
        self.notifier = notifier

    def apply_for_permit(self, user_id: str, permit_type: PermitType, zone_id: str) -> Permit:
        """UC-01 steps 1-5 (request + attempt payment in one call, like a
        hosted-checkout flow: the gateway responds synchronously here)."""
        user = self.store.get_user(user_id)
        role = user.get_role().value if user else None
        allowed = ALLOWED_TYPES_BY_ROLE.get(role, set())
        if permit_type not in allowed and permit_type != PermitType.VISITOR_DAY:
            raise PermitTypeNotAllowed(f"{role} may not apply for {permit_type.value}")

        # BR-03: a zone belongs to one user type, so a student cannot buy a staff-zone permit
        zone = self.store.zones.get(zone_id)
        if zone is None or zone.allowed_type.value != role:
            raise ZoneNotAllowed(f"Zone {zone_id} is not available for {role.lower() if role else 'this user'} permits")

        vehicle = self.store.vehicle_for_user(user_id)
        if vehicle is None:
            raise NoVehicleRegistered("Register a vehicle before applying for a permit")

        if vehicle.get_active_permit() is not None or vehicle.get_pending_permit() is not None:
            raise PermitAlreadyActive("This user already has an active or pending permit (BR-01)")

        now = self.clock.now()
        start = now.date()
        end = start + timedelta(days=PERMIT_PERIOD_DAYS[permit_type])
        price = PERMIT_PRICES[permit_type]
        permit = Permit(
            permit_id=None, user_id=user_id, plate_number=vehicle.plate_number,
            permit_type=permit_type, zone_id=zone_id, start_date=start, end_date=end,
            requested_at=now, price=price,
        )
        self.store.add_permit(permit)

        # step 5-6: send to payment gateway (synchronous fake)
        self._pay_and_activate(permit)
        return permit

    def _pay_and_activate(self, permit: Permit) -> None:
        payment = Payment(payment_id=None, amount=permit.price, purpose="PERMIT",
                           reference_id=permit.permit_id)
        self.store.add_payment(payment)
        permit.payment_id = payment.payment_id
        success, ref = self.gateway.charge(permit.price, permit.permit_id)
        if success:
            payment.confirm(ref, self.clock.now())
            permit.activate()
            gate_ids = [g for lot in self.store.lots.values() for g in lot.gates]
            for g in gate_ids:
                g.cached_plates.add(permit.plate_number)
            self.notifier.send(permit.user_id, f"Your permit {permit.permit_id[:8]} is now Active.")
        else:
            payment.fail()
            # stays Pending Payment; caller / sweep_timeouts can cancel later
            raise PaymentFailed("Payment failed; the permit request remains Pending Payment")

    def retry_payment(self, permit_id: str) -> Permit:
        """UC-01 alt flow 6a: user tries paying again after a failure."""
        permit = self.store.get_permit(permit_id)
        if permit is None or permit.status != PermitStatus.PENDING_PAYMENT:
            raise ValueError("No pending permit to retry payment for")
        self._pay_and_activate(permit)
        return permit

    def sweep_timeouts(self) -> list[Permit]:
        """BR-04: cancel any Pending Payment permit older than 48h.
        Call this periodically (or before any read) to apply the rule."""
        cancelled = []
        now = self.clock.now()
        for permit in self.store.permits.values():
            if permit.is_pending_timed_out(now):
                permit.cancel()
                cancelled.append(permit)
                self.notifier.send(permit.user_id, "Your permit request was cancelled (not paid within 48 hours).")
        return cancelled

    def renew_permit(self, permit_id: str) -> Permit:
        """FR9, BR-05, AT-15(a): renew in the last 14 days *after payment*.
        Order matters: validate -> charge -> change. A refused renewal is
        never charged, and a failed charge leaves the permit untouched."""
        permit = self.store.get_permit(permit_id)
        if permit is None:
            raise ValueError("Permit not found")
        now = self.clock.now()
        permit.check_renewable(now)                       # raises before any money moves
        payment = Payment(payment_id=None, amount=permit.price, purpose="PERMIT_RENEWAL",
                          reference_id=permit.permit_id)
        self.store.add_payment(payment)
        success, ref = self.gateway.charge(permit.price, permit.permit_id)
        if not success:
            payment.fail()
            raise PaymentFailed("Payment failed; the permit was not renewed")
        payment.confirm(ref, now)
        new_end = permit.end_date + timedelta(days=PERMIT_PERIOD_DAYS[permit.type])
        permit.renew(new_end, now)
        self.notifier.send(permit.user_id, f"Your permit has been renewed until {new_end}.")
        return permit

    def cancel_permit(self, permit_id: str) -> Permit:
        """FR9, BR-05: holder can cancel an Active permit at any time."""
        permit = self.store.get_permit(permit_id)
        if permit is None:
            raise ValueError("Permit not found")
        permit.cancel()
        for g in self.store.gates.values():
            g.cached_plates.discard(permit.plate_number)
        self.notifier.send(permit.user_id, "Your permit has been cancelled.")
        return permit

    def sweep_expirations(self) -> list[Permit]:
        """Apply end-date/grace-period expiry across all permits."""
        now = self.clock.now()
        expired = []
        for permit in self.store.permits.values():
            if permit.status in (PermitStatus.ACTIVE, PermitStatus.SUSPENDED) and permit.is_past_grace(now):
                permit.expire()
                expired.append(permit)
        return expired
