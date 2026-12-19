"""Application bootstrap: wires Store + Clock + external fakes + controllers
together (composition root). Both the CLI and the test suite build their
world through this one function so there is a single place that knows
how the pieces fit together."""
from __future__ import annotations

import os

from .clock import Clock, SystemClock
from .controllers import (
    AccessController, AccountController, CitationController, PermitController,
    ReportController, VehicleController, VisitorPassController,
)
from .external import ConsoleNotifier, FakePaymentGateway, Notifier, PaymentGateway
from .persistence import SqliteRepository
from .seed import seed
from .store import Store


class App:
    """Holds the fully wired system. `app.store` is the single source of
    truth; controllers operate on it."""

    def __init__(self, store: Store, clock: Clock, gateway: PaymentGateway, notifier: Notifier):
        self.store = store
        self.clock = clock
        self.gateway = gateway
        self.notifier = notifier
        self.permits = PermitController(store, clock, gateway, notifier)
        self.access = AccessController(store, clock)
        self.citations = CitationController(store, clock, gateway, notifier)
        self.visitor_passes = VisitorPassController(store, clock, notifier)
        self.reports = ReportController(store)
        self.vehicles = VehicleController(store, notifier)
        self.accounts = AccountController(store, notifier)

    def run_periodic_sweeps(self) -> None:
        """BR-04, BR-10, BR-12, permit expiry, visitor-pass expiry.
        In a real deployment this would run on a schedule (e.g. every
        minute); the CLI calls it on each menu loop instead."""
        self.permits.sweep_timeouts()
        self.permits.sweep_expirations()
        self.citations.sweep_overdue()
        self.visitor_passes.sweep_expirations()


def build_app(clock: Clock | None = None) -> App:
    """Fresh in-memory app with demo seed data (used by tests and by the
    CLI when no database file exists yet)."""
    store = Store()
    seed(store)
    return App(store, clock or SystemClock(), FakePaymentGateway(), ConsoleNotifier())


def load_or_seed_app(db_path: str = "scppms.db", clock: Clock | None = None,
                     notifier: Notifier | None = None,
                     check_same_thread: bool = True) -> tuple[App, SqliteRepository]:
    """Used by the CLI: load an existing SQLite database, or seed a new
    one if this is the first run."""
    is_new = not os.path.exists(db_path)
    repo = SqliteRepository(db_path, check_same_thread)
    if is_new:
        store = Store()
        seed(store)
        repo.save(store)
    else:
        store = repo.load()
    app = App(store, clock or SystemClock(), FakePaymentGateway(), notifier or ConsoleNotifier())
    return app, repo
