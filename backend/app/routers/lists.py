"""The six master lists share one set of endpoints: list/search, create, get, patch,
CSV import and CSV template. Each list only declares its model, schemas, search columns and
who may change it.

Rules: only the client admin adds or changes customers, drivers, trucks, trailers and carriers,
and assigns each customer to a dispatcher. Dispatchers may add pickup/delivery locations, and
see only the customers assigned to them. Every row belongs to one company.
"""

import csv
import io
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from pydantic import BaseModel, ValidationError
from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.db import Base, get_db
from app.models.lists import Carrier, Customer, Driver, Location, Trailer, Truck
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
    TrailerIn,
    TrailerOut,
    TruckIn,
    TruckOut,
)
from app.security import Ctx, get_owned, log_audit, require_role

READERS = require_role("admin", "dispatcher", "accounts")
ADMIN = require_role("admin")
DISPATCH = require_role("admin", "dispatcher")
MAX_CSV_BYTES = 2 * 1024 * 1024


@dataclass
class ListSpec:
    path: str
    model: type[Base]
    schema_in: type[BaseModel]
    schema_out: type[BaseModel]
    search: Sequence[InstrumentedAttribute[Any]]
    order: Sequence[InstrumentedAttribute[Any]]
    editors: Callable[..., Ctx]


SPECS = [
    ListSpec("customers", Customer, CustomerIn, CustomerOut,
             [Customer.name, Customer.contact_name, Customer.city, Customer.email],
             [Customer.name], ADMIN),
    ListSpec("locations", Location, LocationIn, LocationOut,
             [Location.name, Location.city, Location.state, Location.postal_code],
             [Location.name], DISPATCH),
    ListSpec("drivers", Driver, DriverIn, DriverOut,
             [Driver.first_name, Driver.last_name, Driver.phone, Driver.cdl_number],
             [Driver.last_name, Driver.first_name], ADMIN),
    ListSpec("trucks", Truck, TruckIn, TruckOut,
             [Truck.unit_number, Truck.make, Truck.plate, Truck.vin], [Truck.unit_number], ADMIN),
    ListSpec("trailers", Trailer, TrailerIn, TrailerOut,
             [Trailer.unit_number, Trailer.trailer_type, Trailer.plate], [Trailer.unit_number],
             ADMIN),
    ListSpec("carriers", Carrier, CarrierIn, CarrierOut,
             [Carrier.name, Carrier.mc_number, Carrier.dot_number, Carrier.city],
             [Carrier.name], ADMIN),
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


def visible(query: Select[Any], model: type[Base], ctx: Ctx) -> Select[Any]:
    """This company's rows; for a dispatcher, only the customers assigned to them."""
    query = query.where(model.company_id == ctx.company_id)  # type: ignore[attr-defined]
    if model is Customer and ctx.role == "dispatcher":
        query = query.where(Customer.dispatcher_id == ctx.user.id)
    return query


def check_dispatcher(db: Session, ctx: Ctx, user_id: uuid.UUID | None) -> None:
    """A customer can only be assigned to an active dispatcher of the same company."""
    if user_id is None:
        return
    user = db.get(User, user_id)
    if (
        user is None
        or user.company_id != ctx.company_id
        or user.role != "dispatcher"
        or not user.is_active
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose an active dispatcher.")


def _register(spec: ListSpec) -> None:  # noqa: C901 - one closure per endpoint, kept together
    model, In, Out = spec.model, spec.schema_in, spec.schema_out
    entity = spec.path[:-1]

    def get_visible(db: Session, item_id: uuid.UUID, ctx: Ctx) -> Any:
        row: Any = get_owned(db, model, item_id, ctx, entity)
        if model is Customer and ctx.role == "dispatcher" and row.dispatcher_id != ctx.user.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"That {entity} was not found.")
        return row

    @router.get(f"/{spec.path}", response_model=Page, name=f"list_{spec.path}")
    def list_items(
        q: str | None = None,
        active: bool | None = None,
        page: int = 1,
        page_size: int = 50,
        ctx: Ctx = Depends(READERS),
        db: Session = Depends(get_db),
    ) -> Page:
        query = visible(select(model), model, ctx)
        if q and q.strip():
            like = f"%{q.strip()}%"
            query = query.where(or_(*(col.ilike(like) for col in spec.search)))
        if active is not None:
            query = query.where(model.is_active.is_(active))  # type: ignore[attr-defined]
        total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
        page_size = max(1, min(page_size, 500))
        rows = db.scalars(
            query.order_by(*spec.order).offset((max(page, 1) - 1) * page_size).limit(page_size)
        ).unique()
        return Page(items=[Out.model_validate(r) for r in rows], total=total)

    @router.get(f"/{spec.path}/template.csv", dependencies=[Depends(spec.editors)],
                name=f"template_{spec.path}")  # fmt: skip
    def template() -> Response:
        skip = {"is_active", "dispatcher_id"}
        header = ",".join(f for f in In.model_fields if f not in skip)
        return Response(
            header + "\n",
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{spec.path}-template.csv"'},
        )

    @router.post(f"/{spec.path}", response_model=Out, status_code=201, name=f"create_{entity}")
    def create(
        body: In,  # type: ignore[valid-type]
        request: Request,
        ctx: Ctx = Depends(spec.editors),
        db: Session = Depends(get_db),
    ) -> Any:
        data = body.model_dump()  # type: ignore[attr-defined]
        check_dispatcher(db, ctx, data.get("dispatcher_id"))
        row: Any = model(**data, company_id=ctx.company_id)
        db.add(row)
        _save(db, spec, commit=False)
        log_audit(db, request, f"{entity}_created", actor_id=ctx.user.id,
                  company_id=ctx.company_id, entity_type=entity, entity_id=row.id)  # fmt: skip
        _save(db, spec)
        db.refresh(row)
        return row

    @router.get(f"/{spec.path}/{{item_id}}", response_model=Out, name=f"get_{entity}")
    def get_one(
        item_id: uuid.UUID, ctx: Ctx = Depends(READERS), db: Session = Depends(get_db)
    ) -> Any:
        return get_visible(db, item_id, ctx)

    @router.patch(f"/{spec.path}/{{item_id}}", response_model=Out, name=f"update_{entity}")
    def update(
        item_id: uuid.UUID,
        body: dict[str, Any],
        request: Request,
        ctx: Ctx = Depends(spec.editors),
        db: Session = Depends(get_db),
    ) -> Any:
        row = get_visible(db, item_id, ctx)
        try:  # PATCH: merge the change over the stored row, then validate the whole thing
            merged = In.model_validate({**_row_dict(row, In), **body})
        except ValidationError as e:  # same 422 shape as a bad POST body
            raise RequestValidationError(
                [{**err, "loc": ("body", *err["loc"])} for err in e.errors()]
            ) from None
        changes = {k: v for k, v in merged.model_dump().items() if getattr(row, k) != v}
        if "dispatcher_id" in changes:
            check_dispatcher(db, ctx, changes["dispatcher_id"])
        for key, value in changes.items():
            setattr(row, key, value)
        if changes:
            details = {k: str(v) for k, v in changes.items()}
            log_audit(db, request, f"{entity}_changed", actor_id=ctx.user.id,
                      company_id=ctx.company_id, entity_type=entity, entity_id=row.id,
                      details=details)  # fmt: skip
        _save(db, spec)
        db.refresh(row)
        return row

    @router.post(f"/{spec.path}/import", response_model=ImportResult, name=f"import_{spec.path}")
    async def import_csv(
        file: UploadFile,
        request: Request,
        ctx: Ctx = Depends(spec.editors),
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
            values.pop("dispatcher_id", None)  # assigned in the app, not by import
            try:
                item = In.model_validate(values)
            except ValidationError as e:
                msg = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
                errors.append({"row": line, "message": msg})
                continue
            unit = getattr(item, "unit_number", None)
            if unit is not None:
                exists = db.scalar(
                    select(model.id).where(  # type: ignore[attr-defined]
                        model.company_id == ctx.company_id,  # type: ignore[attr-defined]
                        model.unit_number == unit,  # type: ignore[attr-defined]
                    )
                )
                if unit in seen_units or exists:
                    errors.append({"row": line, "message": f"unit_number {unit} already exists"})
                    continue
                seen_units.add(unit)
            db.add(model(**item.model_dump(), company_id=ctx.company_id))
            imported += 1
        log_audit(db, request, f"{spec.path}_imported", actor_id=ctx.user.id,
                  company_id=ctx.company_id, entity_type=entity,
                  details={"imported": imported, "rejected": len(errors)})  # fmt: skip
        db.commit()
        return ImportResult(imported=imported, rejected=len(errors), errors=errors)


for _spec in SPECS:
    _register(_spec)
