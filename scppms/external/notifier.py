"""Stands in for FR-wide email/SMS/in-app notifications (out of scope:
actually sending email/SMS). Controllers depend on this interface only."""
from __future__ import annotations

from abc import ABC, abstractmethod


class Notifier(ABC):
    @abstractmethod
    def send(self, user_id: str, message: str) -> None:
        raise NotImplementedError


class ConsoleNotifier(Notifier):
    """Prints to stdout and keeps an in-memory log (handy for tests/CLI)."""

    def __init__(self):
        self.log: list[tuple[str, str]] = []

    def send(self, user_id: str, message: str) -> None:
        self.log.append((user_id, message))
        print(f"  [notification -> {user_id}] {message}")
