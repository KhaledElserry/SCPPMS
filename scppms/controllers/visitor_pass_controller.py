"""
VisitorPassController - UC-06 (Request Visitor Pass / FR10, BR-06).
Matches SD5 and AD5.
"""
from __future__ import annotations

from datetime import date

from ..clock import Clock
from ..exceptions import DailyPassLimitReached
from ..external import Notifier
from ..models import VisitorPass
from ..store import Store


class VisitorPassController:
    def __init__(self, store: Store, clock: Clock, notifier: Notifier):
        self.store = store
        self.clock = clock
        self.notifier = notifier

    def request_pass(self, host_id: str, visitor_name: str, visitor_phone: str,
                      plate: str, visit_date: date) -> VisitorPass:
        if visit_date < self.clock.now().date():
            raise ValueError("Visit date cannot be in the past")

        host = self.store.get_user(host_id)
        limit = host.get_daily_pass_limit() if host else 0
        existing = self.store.passes_for_host(host_id, visit_date)
        active_count = sum(1 for p in existing if p.status.value in ("REQUESTED", "APPROVED", "USED"))

        vp = VisitorPass(None, host_id, visitor_name, visitor_phone, plate, visit_date)
        self.store.add_visitor_pass(vp)

        if active_count >= limit:
            vp.reject()
            raise DailyPassLimitReached(f"Daily visitor pass limit ({limit}) reached for {visit_date}")

        vp.approve()
        self.notifier.send(host_id, f"Visitor pass for {visitor_name} on {visit_date} approved.")
        # SMS to visitor is simulated via the same notifier, keyed by phone
        self.notifier.send(visitor_phone, f"Your campus visitor pass for {visit_date} is ready. "
                                           f"Open it on the day of your visit to show your QR code.")
        return vp

    def cancel_pass(self, pass_id: str) -> VisitorPass:
        vp = self.store.visitor_passes[pass_id]
        vp.cancel()
        return vp

    def sweep_expirations(self) -> list[VisitorPass]:
        now = self.clock.now()
        expired = []
        for vp in self.store.visitor_passes.values():
            if vp.mark_expired_if_due(now):
                expired.append(vp)
        return expired
