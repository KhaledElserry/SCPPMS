"""
Dependency Inversion Principle in practice.

The real university payment gateway is out of scope for the prototype
(Section 2 / C-08: card data never touches our servers). Controllers
depend only on this abstract PaymentGateway interface, never on a
concrete implementation, so swapping the fake for a real gateway
integration later means writing one new class -- nothing in
PermitController or CitationController has to change.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class PaymentGateway(ABC):
    @abstractmethod
    def charge(self, amount: float, reference_id: str) -> tuple[bool, str]:
        """Returns (success, gateway_reference)."""
        raise NotImplementedError


class FakePaymentGateway(PaymentGateway):
    """Simulates the external payment gateway for the prototype.

    By default every charge succeeds. Tests / demos can force the next
    call(s) to fail via `fail_next()` to exercise BR-04's failure path.
    """

    def __init__(self):
        self._force_fail_count = 0
        self._counter = 0

    def fail_next(self, times: int = 1) -> None:
        self._force_fail_count += times

    def charge(self, amount: float, reference_id: str) -> tuple[bool, str]:
        self._counter += 1
        if self._force_fail_count > 0:
            self._force_fail_count -= 1
            return False, ""
        return True, f"GW-{self._counter:06d}"
