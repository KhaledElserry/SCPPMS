"""Domain exceptions. Controllers raise these instead of returning magic values,
so the CLI (or any other view) can catch them and show a clear message."""


class DomainError(Exception):
    """Base class for all expected business-rule violations."""


class PlateAlreadyRegistered(DomainError):
    pass


class VehicleAlreadyRegistered(DomainError):
    pass


class PermitAlreadyActive(DomainError):
    pass


class NoVehicleRegistered(DomainError):
    pass


class PermitTypeNotAllowed(DomainError):
    pass


class ZoneNotAllowed(DomainError):
    pass


class PaymentFailed(DomainError):
    pass


class RenewalWindowClosed(DomainError):
    pass


class AppealWindowClosed(DomainError):
    pass


class AppealAlreadyExists(DomainError):
    pass


class AppealAlreadyDecided(DomainError):
    pass


class DailyPassLimitReached(DomainError):
    pass


class InvalidQrCode(DomainError):
    pass


class LotFullError(DomainError):
    pass


class NotFoundError(DomainError):
    pass


class NotAuthorized(DomainError):
    pass


class AccountAlreadyExists(DomainError):
    pass


class RoleNotAllowed(NotAuthorized):
    pass
