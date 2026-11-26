"""The six master lists share one set of endpoints: list/search, create, get, patch,
CSV import and CSV template. Each list only declares its model, schemas and search columns."""

import csv
import io
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.db import Base, get_db
from app.models.lists import (
    Carrier,
    Customer,
    Driver,
    DriverRecurringItem,
    Location,
    Trailer,
    Truck,
)
from app.models.user import User
from app.schemas.lists import (
    CarrierIn,
    CarrierOut,
    CustomerIn,
    CustomerOut,
    DriverIn,
    DriverOut,
    ImportResult,
    LocationIn,
    LocationOut,
    RecurringItemIn,
    RecurringItemOut,
    TrailerIn,
    TrailerOut,
    TruckIn,
    TruckOut,
)
from app.security import log_audit, require_role

ANY_ROLE = require_role("admin", "dispatcher", "accounting")
EDITORS = require_role("admin", "dispatcher")  # Accounting views lists but cannot change them
MAX_CSV_BYTES = 2 * 1024 * 1024


@dataclass
class ListSpec:
    path: str
    model: type[Base]
    schema_in: type[BaseModel]
    schema_out: type[BaseModel]
    search: Sequence[InstrumentedAttribute[Any]]
    order: Sequence[InstrumentedAttribute[Any]]


SPECS = [
    ListSpec("customers", Customer, CustomerIn, CustomerOut,
             [Customer.name, Customer.contact_name, Customer.city, Customer.email],
             [Customer.name]),
    ListSpec("locations", Location, LocationIn, LocationOut,
             [Location.name, Location.city, Location.state, Location.postal_code],
             [Location.name]),
    ListSpec("drivers", Driver, DriverIn, DriverOut,
             [Driver.first_name, Driver.last_name, Driver.phone, Driver.cdl_number],
             [Driver.last_name, Driver.first_name]),
    ListSpec("trucks", Truck, TruckIn, TruckOut,
             [Truck.unit_number, Truck.make, Truck.plate, Truck.vin], [Truck.unit_number]),
    ListSpec("trailers", Trailer, TrailerIn, TrailerOut,
             [Trailer.unit_number, Trailer.trailer_type, Trailer.plate], [Trailer.unit_number]),
    ListSpec("carriers", Carrier, CarrierIn, CarrierOut,
             [Carrier.name, Carrier.mc_number, Carrier.dot_number, Carrier.city],
             [Carrier.name]),
]  # fmt: skip

router = APIRouter(tags=["lists"])


class Page(BaseModel):
    items: list[Any]
    total: int


def _row_dict(row: Base, schema: type[BaseModel]) -> dict[str, Any]:
    return {k: getattr(row, k) for k in schema.model_fields}


def _save(db: Session, spec: ListSpec, *, commit: bool = True) -> None:
    try:
        db.commit() if commit else db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"A {spec.path[:-1]} with that unit number already exists."
        ) from None


def _register(spec: ListSpec) -> None:  # noqa: C901 - one closure per endpoint, kept together
    model, In, Out = spec.model, spec.schema_in, spec.schema_out
    entity = spec.path[:-1]

    def get_or_404(db: Session, item_id: uuid.UUID) -> Any:
        row = db.get(model, item_id)
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"That {entity} was not found.")
        return row

    @router.get(f"/{spec.path}", response_model=Page, dependencies=[Depends(ANY_ROLE)],
                name=f"list_{spec.path}")  # fmt: skip
    def list_items(
        q: str | None = None,
        active: bool | None = None,
        page: int = 1,
        page_size: int = 50,
        db: Session = Depends(get_db),
    ) -> Page:
        query = select(model)
        if q and q.strip():
            like = f"%{q.strip()}%"
            query = query.where(or_(*(col.ilike(like) for col in spec.search)))
        if active is not None:
            query = query.where(model.is_active.is_(active))  # type: ignore[attr-defined]
        total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
        page_size = max(1, min(page_size, 500))
        rows = db.scalars(
            query.order_by(*spec.order).offset((max(page, 1) - 1) * page_size).limit(page_size)
        ).all()
        return Page(items=[Out.model_validate(r) for r in rows], total=total)

    @router.get(f"/{spec.path}/template.csv", dependencies=[Depends(ANY_ROLE)],
                name=f"template_{spec.path}")  # fmt: skip
    def template() -> Response:
        header = ",".join(f for f in In.model_fields if f != "is_active")
        return Response(
            header + "\n",
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{spec.path}-template.csv"'},
        )

    @router.post(f"/{spec.path}", response_model=Out, status_code=201, name=f"create_{entity}")
    def create(
        body: In,  # type: ignore[valid-type]
        request: Request,
        user: User = Depends(EDITORS),
        db: Session = Depends(get_db),
    ) -> Any:
        row: Any = model(**body.model_dump())  # type: ignore[attr-defined]
        db.add(row)
        _save(db, spec, commit=False)
        log_audit(db, request, f"{entity}_created", actor_id=user.id, entity_type=entity,
                  entity_id=row.id)  # fmt: skip
        _save(db, spec)
        return row

    @router.get(f"/{spec.path}/{{item_id}}", response_model=Out,
                dependencies=[Depends(ANY_ROLE)], name=f"get_{entity}")  # fmt: skip
    def get_one(item_id: uuid.UUID, db: Session = Depends(get_db)) -> Any:
        return get_or_404(db, item_id)

    @router.patch(f"/{spec.path}/{{item_id}}", response_model=Out, name=f"update_{entity}")
    def update(
        item_id: uuid.UUID,
        body: dict[str, Any],
        request: Request,
        user: User = Depends(EDITORS),
        db: Session = Depends(get_db),
    ) -> Any:
        row = get_or_404(db, item_id)
        try:  # PATCH: merge the change over the stored row, then validate the whole thing
            merged = In.model_validate({**_row_dict(row, In), **body})
        except ValidationError as e:  # same 422 shape as a bad POST body
            raise RequestValidationError(
                [{**err, "loc": ("body", *err["loc"])} for err in e.errors()]
            ) from None
        changes = {k: v for k, v in merged.model_dump().items() if getattr(row, k) != v}
        for key, value in changes.items():
            setattr(row, key, value)
        if changes:
            details = {k: str(v) for k, v in changes.items()}
            log_audit(db, request, f"{entity}_changed", actor_id=user.id, entity_type=entity,
                      entity_id=row.id, details=details)  # fmt: skip
        _save(db, spec)
        return row

    @router.post(f"/{spec.path}/import", response_model=ImportResult, name=f"import_{spec.path}")
    async def import_csv(
        file: UploadFile,
        request: Request,
        user: User = Depends(EDITORS),
        db: Session = Depends(get_db),
    ) -> ImportResult:
        raw = await file.read(MAX_CSV_BYTES + 1)
        if len(raw) > MAX_CSV_BYTES:
            raise HTTPException(413, "CSV files can be at most 2 MB.")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(400, "Save the CSV as UTF-8 and try again.") from None
        reader = csv.DictReader(io.StringIO(text))
        errors: list[dict[str, object]] = []
        imported = 0
        seen_units: set[str] = set()
        for line, raw_row in enumerate(reader, start=2):  # row 1 is the header
            values = {(k or "").strip(): v for k, v in raw_row.items()}
            try:
                item = In.model_validate(values)
            except ValidationError as e:
                msg = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
                errors.append({"row": line, "message": msg})
                continue
            unit = getattr(item, "unit_number", None)
            if unit is not None:
                exists = db.scalar(select(model.id).where(model.unit_number == unit))  # type: ignore[attr-defined]
                if unit in seen_units or exists:
                    errors.append({"row": line, "message": f"unit_number {unit} already exists"})
                    continue
                seen_units.add(unit)
            db.add(model(**item.model_dump()))
            imported += 1
        log_audit(db, request, f"{spec.path}_imported", actor_id=user.id, entity_type=entity,
                  details={"imported": imported, "rejected": len(errors)})  # fmt: skip
        db.commit()
        return ImportResult(imported=imported, rejected=len(errors), errors=errors)


for _spec in SPECS:
    _register(_spec)


# ---- Driver recurring items (applied once per settlement) ---------------------------------


@router.get("/drivers/{driver_id}/recurring-items", response_model=list[RecurringItemOut],
            dependencies=[Depends(ANY_ROLE)])  # fmt: skip
def list_recurring(driver_id: uuid.UUID, db: Session = Depends(get_db)) -> Any:
    return db.scalars(
        select(DriverRecurringItem)
        .where(DriverRecurringItem.driver_id == driver_id)
        .order_by(DriverRecurringItem.created_at)
    ).all()


@router.post("/drivers/{driver_id}/recurring-items", response_model=RecurringItemOut,
             status_code=201)  # fmt: skip
def add_recurring(
    driver_id: uuid.UUID,
    body: RecurringItemIn,
    user: User = Depends(EDITORS),
    db: Session = Depends(get_db),
) -> Any:
    if db.get(Driver, driver_id) is None:
        raise HTTPException(404, "That driver was not found.")
    item = DriverRecurringItem(driver_id=driver_id, **body.model_dump())
    db.add(item)
    db.commit()
    return item


@router.patch("/drivers/{driver_id}/recurring-items/{item_id}", response_model=RecurringItemOut)
def update_recurring(
    driver_id: uuid.UUID,
    item_id: uuid.UUID,
    body: RecurringItemIn,
    user: User = Depends(EDITORS),
    db: Session = Depends(get_db),
) -> Any:
    item = db.get(DriverRecurringItem, item_id)
    if item is None or item.driver_id != driver_id:
        raise HTTPException(404, "That item was not found.")
    for k, v in body.model_dump().items():
        setattr(item, k, v)
    db.commit()
    return item
