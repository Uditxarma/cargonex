"""Load status lifecycle. The only place that decides which moves are allowed.

Dispatch side: pending → open → ... → delivered → to_invoice. Moving a load to To Invoice
hands it to Accounts: it leaves the dispatcher's screens. Accounts turns it into an invoice
(invoiced) or reopens it (back to delivered, with the dispatcher). Those two moves happen in
the accounts endpoints, never through the status endpoint.
"""

from fastapi import HTTPException, status

from app.models.load import Load

LABELS = {
    "pending": "Pending", "open": "Open", "covered": "Covered", "dispatched": "Dispatched",
    "loading": "Loading", "on_route": "On Route", "unloading": "Unloading",
    "in_yard": "In Yard", "delivered": "Delivered", "to_invoice": "To Invoice",
    "invoiced": "Invoiced", "refused": "Refused", "deleted": "Deleted",
}  # fmt: skip

TRANSITIONS: dict[str, set[str]] = {
    "pending": {"open", "refused", "deleted"},
    "open": {"covered", "dispatched", "refused", "deleted"},
    "covered": {"dispatched", "open", "refused", "deleted"},
    "dispatched": {"loading", "on_route", "open"},
    "loading": {"on_route"},
    "on_route": {"unloading", "in_yard", "delivered"},
    "in_yard": {"on_route", "unloading"},
    "unloading": {"delivered"},
    "delivered": {"to_invoice", "on_route"},
    "to_invoice": set(),  # Accounts: invoice or reopen
    "invoiced": set(),  # Accounts: reopen
    "refused": set(),  # restore only, see allowed_moves
    "deleted": set(),
}

BOARD = ("pending", "open", "covered", "dispatched", "loading", "on_route", "unloading", "in_yard")
ACTIVE = ("dispatched", "loading", "on_route", "unloading", "in_yard")  # truck is busy
WITH_ACCOUNTS = ("to_invoice", "invoiced")  # hidden from dispatchers, locked for editing
NEEDS_ASSIGNMENT = {"dispatched", "loading", "on_route", "unloading", "in_yard", "delivered",
                    "to_invoice", "invoiced"}  # fmt: skip


def allowed_moves(load: Load, role: str) -> list[str]:
    if role == "accounts":
        return []  # Accounts works through the accounts portal
    if load.status in ("refused", "deleted"):
        moves = {load.previous_status} if load.previous_status else set()
    else:
        moves = set(TRANSITIONS[load.status])
    return sorted(moves, key=list(LABELS).index)


def check_move(load: Load, to: str, role: str) -> None:
    """Raise 409 with a readable message when the move is not allowed."""
    if to not in LABELS:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Unknown status '{to}'.")
    if to not in allowed_moves(load, role):
        if load.status in WITH_ACCOUNTS:
            msg = "This load is with Accounts. Ask Accounts or an admin to reopen it."
        else:
            msg = f"A load cannot move from {LABELS[load.status]} to {LABELS[to]}."
        raise HTTPException(status.HTTP_409_CONFLICT, msg)
    if to in NEEDS_ASSIGNMENT and not is_assigned(load):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Assign a driver and truck, or a carrier, before moving to {LABELS[to]}.",
        )


def is_assigned(load: Load) -> bool:
    if load.assignment_type == "driver":
        return load.driver_id is not None and load.truck_id is not None
    if load.assignment_type == "carrier":
        return load.carrier_id is not None
    return False
