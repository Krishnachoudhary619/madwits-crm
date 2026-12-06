from enum import StrEnum


class UserRole(StrEnum):
    ADMIN = "ADMIN"
    STAFF = "STAFF"
    OWNER = "OWNER"
    ACCOUNTANT = "ACCOUNTANT"
    DESIGNER = "DESIGNER"
    PRODUCTION = "PRODUCTION"
    OFFICE = "OFFICE"


class LeadStatus(StrEnum):
    NEW_INQUIRY = "NEW_INQUIRY"
    QUOTATION_PREPARED = "QUOTATION_PREPARED"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    CONFIRMED = "CONFIRMED"
    COMPLETED = "COMPLETED"
    LOST = "LOST"
    CANCELLED = "CANCELLED"


LEAD_STATUS_VALUES = tuple(status.value for status in LeadStatus)
USER_ROLE_VALUES = tuple(role.value for role in UserRole)

# Same-status updates are allowed without appearing here. Reopening
# LOST/CANCELLED/CONFIRMED is not implemented (policy is unresolved).
LEAD_STATUS_TRANSITIONS: dict[LeadStatus, frozenset[LeadStatus]] = {
    LeadStatus.NEW_INQUIRY: frozenset(
        {
            LeadStatus.QUOTATION_PREPARED,
            LeadStatus.AWAITING_CONFIRMATION,
            LeadStatus.LOST,
            LeadStatus.CANCELLED,
        }
    ),
    LeadStatus.QUOTATION_PREPARED: frozenset(
        {
            LeadStatus.AWAITING_CONFIRMATION,
            LeadStatus.CONFIRMED,
            LeadStatus.LOST,
            LeadStatus.CANCELLED,
        }
    ),
    LeadStatus.AWAITING_CONFIRMATION: frozenset(
        {
            LeadStatus.QUOTATION_PREPARED,
            LeadStatus.CONFIRMED,
            LeadStatus.LOST,
            LeadStatus.CANCELLED,
        }
    ),
    LeadStatus.CONFIRMED: frozenset({LeadStatus.COMPLETED, LeadStatus.CANCELLED}),
    LeadStatus.COMPLETED: frozenset({LeadStatus.CONFIRMED, LeadStatus.CANCELLED}),
    LeadStatus.LOST: frozenset(),
    LeadStatus.CANCELLED: frozenset(),
}

BILLABLE_LEAD_STATUSES = frozenset({LeadStatus.CONFIRMED, LeadStatus.COMPLETED})
ORDER_LEAD_STATUS_VALUES = tuple(status.value for status in BILLABLE_LEAD_STATUSES)

class PaymentStatus(StrEnum):
    UNPAID = "UNPAID"
    PARTIALLY_PAID = "PARTIALLY_PAID"
    PAID = "PAID"


# Validated in the service layer. Not a closed database enum so additional
# configured methods can be added later without a schema change.
PAYMENT_METHODS = ("CASH", "UPI", "BANK_TRANSFER")
PAYMENT_STATUS_VALUES = tuple(status.value for status in PaymentStatus)
