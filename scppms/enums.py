"""All enumerations used across SCPPMS, matching the Class Diagram note."""
from __future__ import annotations

from enum import Enum


class Role(str, Enum):
    STUDENT = "STUDENT"
    STAFF = "STAFF"
    VISITOR = "VISITOR"
    PEO = "PEO"
    POLICE = "POLICE"
    ADMIN = "ADMIN"
    FINANCE = "FINANCE"


class OfficerType(str, Enum):
    PEO = "PEO"
    POLICE = "POLICE"


class UserType(str, Enum):
    STUDENT = "STUDENT"
    STAFF = "STAFF"
    VISITOR = "VISITOR"


class PermitType(str, Enum):
    STUDENT_SEMESTER = "STUDENT_SEMESTER"
    STUDENT_DAILY = "STUDENT_DAILY"
    STAFF_ANNUAL = "STAFF_ANNUAL"
    VISITOR_DAY = "VISITOR_DAY"


class PermitStatus(str, Enum):
    PENDING_PAYMENT = "PENDING_PAYMENT"
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    SUSPENDED = "SUSPENDED"
    CANCELLED = "CANCELLED"


class CitationStatus(str, Enum):
    ISSUED = "ISSUED"
    UNDER_APPEAL = "UNDER_APPEAL"
    PAID = "PAID"
    OVERDUE = "OVERDUE"
    DISMISSED = "DISMISSED"


class AppealDecision(str, Enum):
    PENDING = "PENDING"
    UPHELD = "UPHELD"
    DISMISSED = "DISMISSED"


class PassStatus(str, Enum):
    REQUESTED = "REQUESTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    USED = "USED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class PaymentStatus(str, Enum):
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"


class ViolationCode(str, Enum):
    V01 = "V01"  # No valid permit
    V02 = "V02"  # Wrong zone
    V03 = "V03"  # Expired permit after grace period
    V04 = "V04"  # Disabled or reserved stall
    V05 = "V05"  # Over-stay in drop-off area
    V06 = "V06"  # Blocking a fire lane or road


# BR-09: violation code -> fine amount (EGP)
FINE_AMOUNTS: dict[ViolationCode, float] = {
    ViolationCode.V01: 200.0,
    ViolationCode.V02: 100.0,
    ViolationCode.V03: 100.0,
    ViolationCode.V04: 300.0,
    ViolationCode.V05: 100.0,
    ViolationCode.V06: 300.0,
}


class GateDirection(str, Enum):
    ENTRY = "ENTRY"
    EXIT = "EXIT"


class EventType(str, Enum):
    ENTRY = "ENTRY"
    EXIT = "EXIT"
    OVERRIDE = "OVERRIDE"
