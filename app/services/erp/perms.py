"""Five roles, fourteen permissions. See docs/05 section 2."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends

from app.api.deps import get_current_user
from app.models import User
from app.services.erp.common import Forbidden

PERMISSIONS = (
    "Dashboard", "New Bill", "Quotation", "Customer Search", "Sales Register",
    "Edit Bill", "Pending Work", "Update Jobs", "Assign Jobs", "Payments",
    "Expenses", "Purchases", "Reports", "Cancellation Report",
)

ROLE_DEFAULTS: dict[str, tuple[str, ...]] = {
    "ACCOUNTANT": (
        "Dashboard", "New Bill", "Quotation", "Customer Search", "Sales Register",
        "Edit Bill", "Pending Work", "Update Jobs", "Assign Jobs", "Payments",
        "Expenses", "Purchases",
    ),
    "DESIGNER": ("Pending Work", "Update Jobs"),
    "PRODUCTION": ("Pending Work", "Update Jobs"),
    "OFFICE": ("Pending Work", "Update Jobs"),
}

IMPLIED = {
    "Edit Bill": ("New Bill", "Sales Register"),
    "New Bill": ("Sales Register",),
    "Assign Jobs": ("Pending Work", "Update Jobs"),
}

OWNER_ROLES = frozenset({"OWNER", "ADMIN"})
STAFF_ROLES = ("ACCOUNTANT", "DESIGNER", "PRODUCTION", "OFFICE")


def is_owner(user: User) -> bool:
    return user.role in OWNER_ROLES


def effective_permissions(user: User) -> set[str]:
    if is_owner(user):
        return set(PERMISSIONS)
    if user.role == "STAFF":
        # Legacy v1 shop-floor account: every operational permission, never owner-only ones.
        return set(PERMISSIONS)
    granted = {p for p in (user.permissions or ROLE_DEFAULTS.get(user.role, ())) if p in PERMISSIONS}
    for perm in list(granted):
        granted.update(IMPLIED.get(perm, ()))
    return granted


def has(user: User, perm: str) -> bool:
    return perm in effective_permissions(user)


def check(user: User, *perms: str) -> None:
    """Pass if the user holds any one of the listed permissions."""
    if not any(has(user, p) for p in perms):
        raise Forbidden(f"Permission required: {' or '.join(perms)}.")


def check_owner(user: User) -> None:
    if not is_owner(user):
        raise Forbidden("Only the owner can do this.")


def require(*perms: str) -> Callable[..., User]:
    def dependency(user: User = Depends(get_current_user)) -> User:
        check(user, *perms)
        return user

    return dependency


def require_owner(user: User = Depends(get_current_user)) -> User:
    check_owner(user)
    return user
