"""
CitationController - UC-03 (Issue Citation / FR6), UC-04/UC-05 (Appeals / FR8),
UC-08 (Pay Fine / FR13, BR-12). Matches SD3, SD4 and AD3, AD4.
"""
from __future__ import annotations

from ..clock import Clock
from ..enums import AppealDecision, CitationStatus, PermitStatus, ViolationCode
from ..exceptions import AppealAlreadyExists
from ..external import Notifier, PaymentGateway
from ..models import Appeal, Citation, Payment
from ..store import Store


class CitationController:
    def __init__(self, store: Store, clock: Clock, gateway: PaymentGateway, notifier: Notifier):
        self.store = store
        self.clock = clock
        self.gateway = gateway
        self.notifier = notifier

    # ---------------- UC-03: issue a citation (FR6) ----------------
    def issue_citation(self, plate_number: str, violation_code: ViolationCode,
                        gps_location: str, photo_urls: list[str], officer_id: str) -> Citation:
        now = self.clock.now()
        vehicle = self.store.get_vehicle(plate_number)
        permit = vehicle.get_active_permit() if vehicle else None
        # UC-03 alt-flow 2a/2b: a valid, in-grace permit only excuses the
        # permit-related codes (no valid permit / expired permit). It does
        # not excuse independent behaviour violations such as blocking a
        # fire lane (V06) or parking in a disabled/reserved stall (V04).
        permit_related = violation_code in (ViolationCode.V01, ViolationCode.V03)
        if permit_related and permit is not None and permit.is_valid_for(permit.zone_id, now) \
                and not permit.is_past_grace(now):
            raise ValueError("Vehicle has a valid permit and is within grace period; no citation issued")

        citation = Citation(None, plate_number, violation_code, now, gps_location, photo_urls, officer_id)
        self.store.add_citation(citation)
        if vehicle:
            self.notifier.send(vehicle.owner_id, f"New citation {citation.citation_id[:8]} issued: {violation_code.value}.")
        return citation

    # ---------------- UC-04: submit an appeal (FR8) ----------------
    def submit_appeal(self, citation_id: str, reason: str) -> Appeal:
        citation = self.store.citations[citation_id]
        if self.store.appeal_for_citation(citation_id) is not None:
            raise AppealAlreadyExists("An appeal already exists for this citation")
        now = self.clock.now()
        citation.open_appeal(now)  # raises AppealWindowClosed if too late
        appeal = Appeal(None, citation_id, reason, now)
        self.store.add_appeal(appeal)
        return appeal

    # ---------------- UC-05: decide an appeal (FR8, BR-11) ----------------
    def decide_appeal(self, appeal_id: str, upheld: bool, admin_id: str) -> Appeal:
        appeal = self.store.appeals[appeal_id]
        citation = self.store.citations[appeal.citation_id]
        now = self.clock.now()
        decision = AppealDecision.UPHELD if upheld else AppealDecision.DISMISSED
        appeal.decide(decision, admin_id, now)
        citation.apply_decision(upheld, now)
        vehicle = self.store.get_vehicle(citation.plate_number)
        if vehicle:
            msg = ("Your appeal was Upheld: the fine stands, new due date "
                   f"{citation.due_date}." if upheld else "Your appeal was Dismissed: the fine is cancelled.")
            self.notifier.send(vehicle.owner_id, msg)
        return appeal

    # ---------------- UC-08: pay a fine (FR13) ----------------
    def pay_fine(self, citation_id: str) -> Payment:
        citation = self.store.citations[citation_id]
        if citation.status == CitationStatus.UNDER_APPEAL:
            raise ValueError("Cannot pay a citation while its appeal is pending")
        payment = Payment(None, citation.fine_amount, "CITATION", citation_id)
        self.store.add_payment(payment)
        success, ref = self.gateway.charge(citation.fine_amount, citation_id)
        if not success:
            payment.fail()
            raise ValueError("Payment failed; please try again")
        payment.confirm(ref, self.clock.now())
        citation.mark_paid(payment.payment_id)
        self._recheck_tow_eligible(citation.plate_number)
        return payment

    def _recheck_tow_eligible(self, plate_number: str) -> None:
        """BR-12: once overdue count drops below 3, restore the permit."""
        vehicle = self.store.get_vehicle(plate_number)
        if vehicle is None:
            return
        if not vehicle.is_tow_eligible():
            permit = vehicle.get_active_permit()
            if permit is None:
                for p in vehicle.permits:
                    if p.status == PermitStatus.SUSPENDED:
                        p.restore()
                        self.notifier.send(vehicle.owner_id, "Your permit has been restored.")

    # ---------------- BR-10/BR-12: periodic sweep ----------------
    def sweep_overdue(self) -> list[Citation]:
        """Mark citations Overdue past their due date, and flag Tow-Eligible
        vehicles with 3+ overdue citations (suspending their permit)."""
        now = self.clock.now()
        newly_overdue = []
        for citation in self.store.citations.values():
            if citation.mark_overdue_if_due(now):
                newly_overdue.append(citation)
                vehicle = self.store.get_vehicle(citation.plate_number)
                if vehicle and vehicle.is_tow_eligible():
                    permit = vehicle.get_active_permit()
                    if permit:
                        permit.suspend()
                        self.notifier.send(vehicle.owner_id,
                                            "Your vehicle has 3+ overdue citations: it is now "
                                            "Tow-Eligible and your permit has been suspended.")
        return newly_overdue
