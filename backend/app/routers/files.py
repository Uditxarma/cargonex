"""Uploaded files (PODs, BOLs, rate confirmations...). PDF/JPG/PNG only, 10 MB, sniffed from
the bytes. S3 serves them through 5-minute presigned links; local mode through /download."""

import uuid
from datetime import datetime
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.load import File
from app.routers.loads import add_event, get_load
from app.security import Ctx, log_audit, require_role
from app.services import storage

router = APIRouter(prefix="/files", tags=["files"])
ANY_ROLE = require_role("admin", "dispatcher", "accounts")
DISPATCH = require_role("admin", "dispatcher")


class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    entity_type: str
    entity_id: uuid.UUID
    original_name: str
    content_type: str
    size_bytes: int
    category: str


def _get(db: Session, file_id: uuid.UUID, ctx: Ctx) -> File:
    """A file is visible when the load it belongs to is visible to the caller."""
    f = db.get(File, file_id)
    if f is None or f.company_id != ctx.company_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That file was not found.")
    get_load(db, f.entity_id, ctx)
    return f


@router.post("", response_model=FileOut, status_code=201)
async def upload(
    request: Request,
    file: UploadFile,
    entity_type: Literal["load"] = Form(...),
    entity_id: uuid.UUID = Form(...),
    category: Literal["pod", "bol", "ratecon", "other"] = Form("other"),
    ctx: Ctx = Depends(ANY_ROLE),
    db: Session = Depends(get_db),
) -> File:
    entity = get_load(db, entity_id, ctx)
    data = await file.read(storage.MAX_BYTES + 1)
    if len(data) > storage.MAX_BYTES:
        raise HTTPException(413, "Files can be at most 10 MB.")
    content_type = storage.sniff(data)
    if content_type is None:
        raise HTTPException(400, "Only PDF, JPG and PNG files can be uploaded.")
    name = (file.filename or "file").replace("/", "_").replace("\\", "_")[:200]
    key = storage.save(data, content_type, f"companies/{ctx.company_id}/loads/{entity_id}")
    row = File(
        company_id=ctx.company_id, entity_type=entity_type, entity_id=entity_id,
        storage_key=key, original_name=name, content_type=content_type, size_bytes=len(data),
        category=category, uploaded_by=ctx.user.id,
    )  # fmt: skip
    db.add(row)
    add_event(db, entity, ctx.user, "note", note=f"Uploaded {category.upper()}: {name}")
    log_audit(db, request, "file_uploaded", actor_id=ctx.user.id, company_id=ctx.company_id,
              entity_type=entity_type, entity_id=entity_id,
              details={"name": name, "category": category})  # fmt: skip
    db.commit()
    return row


@router.get("", response_model=list[FileOut])
def list_files(
    entity_type: Literal["load"],
    entity_id: uuid.UUID,
    ctx: Ctx = Depends(ANY_ROLE),
    db: Session = Depends(get_db),
) -> list[File]:
    get_load(db, entity_id, ctx)
    return list(
        db.scalars(
            select(File)
            .where(
                File.company_id == ctx.company_id,
                File.entity_type == entity_type,
                File.entity_id == entity_id,
            )
            .order_by(File.created_at.desc())
        )
    )


@router.get("/{file_id}/url")
def file_url(
    file_id: uuid.UUID, ctx: Ctx = Depends(ANY_ROLE), db: Session = Depends(get_db)
) -> dict[str, str]:
    f = _get(db, file_id, ctx)
    return {"url": storage.presigned_url(f.storage_key, f.original_name)
            or f"/api/v1/files/{f.id}/download"}  # fmt: skip


@router.get("/{file_id}/download")
def download(
    file_id: uuid.UUID, ctx: Ctx = Depends(ANY_ROLE), db: Session = Depends(get_db)
) -> Response:
    f = _get(db, file_id, ctx)
    return Response(
        storage.load(f.storage_key),
        media_type=f.content_type,
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(f.original_name)}"},
    )


@router.delete("/{file_id}", status_code=204)
def delete_file(
    file_id: uuid.UUID,
    request: Request,
    ctx: Ctx = Depends(DISPATCH),
    db: Session = Depends(get_db),
) -> None:
    f = _get(db, file_id, ctx)
    db.delete(f)
    log_audit(db, request, "file_deleted", actor_id=ctx.user.id, company_id=ctx.company_id,
              entity_type=f.entity_type, entity_id=f.entity_id,
              details={"name": f.original_name})  # fmt: skip
    db.commit()
    storage.delete(f.storage_key)
