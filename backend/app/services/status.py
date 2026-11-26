"""Load status lifecycle. The only place that decides which moves are allowed."""

from fastapi import HTTPException, status

from app.models.load import Load

LABELS = {
    "pending": "Pending", "open": "Open", "covered": "Covered", "dispatched": "Dispatched",
    "loading": "Loading", "on_route": "On Route", "unloading": "Unloading",
    "in_yard": "In Yard", "delivered": "Delivered", "completed": "Completed",
    "refused": "Refused", "deleted": "Deleted",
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
    "delivered": {"completed", "on_route"},
    "completed": {"delivered"},
    "refused": set(),  # restore only, see allowed_moves
    "deleted": set(),
}

BOARD = ("pending", "open", "covered", "dispatched", "loading", "on_route", "unloading", "in_yard")
ACTIVE = ("dispatched", "loading", "on_route", "unloading", "in_yard")  # truck is busy
NEEDS_ASSIGNMENT = {"dispatched", "loading", "on_route", "unloading", "in_yard", "delivered",
                    "completed"}  # fmt: skip
MONEY_ROLES = {"admin", "accounting"}


def allowed_moves(load: Load, role: str) -> list[str]:
    if load.status in ("refused", "deleted"):
        moves = {load.previous_status} if load.previous_status else set()
    else:
        moves = set(TRANSITIONS[load.status])
    if load.status == "completed" and load.invoice_id:
        moves.discard("delivered")  # un-invoice first
    if role == "accounting":
        # Accounting only closes loads out; everything else is dispatch work.
        moves &= {"completed"} if load.status == "delivered" else {"delivered"}
        if load.status not in ("delivered", "completed"):
            moves = set()
    elif role not in MONEY_ROLES:
        moves.discard("completed")
    return sorted(moves, key=list(LABELS).index)


def check_move(load: Load, to: str, role: str) -> None:
    """Raise 409 (or 403) with a readable message when the move is not allowed."""
    if to not in LABELS:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Unknown status '{to}'.")
    if to == "completed" and role not in MONEY_ROLES and load.status == "delivered":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only Admin or Accounting can mark a load Completed."
        )
    if to not in allowed_moves(load, role):
        if load.status == "completed" and load.invoice_id and to == "delivered":
            msg = "This load is invoiced. Un-invoice it before moving it back."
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
