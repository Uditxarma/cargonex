"""File storage: local disk in development, private S3 in production. Keys are random."""

import secrets
from pathlib import Path
from typing import Any
from urllib.parse import quote

from app.config import settings

MAX_BYTES = 10 * 1024 * 1024
_MAGIC = {
    b"%PDF-": "application/pdf",
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
}
EXTENSIONS = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}


def sniff(data: bytes) -> str | None:
    """Content type from the file's first bytes; the filename is never trusted."""
    return next((t for magic, t in _MAGIC.items() if data.startswith(magic)), None)


def _local(key: str) -> Path:
    root = Path(settings.storage_dir).resolve()
    path = (root / key).resolve()
    if root not in path.parents:  # keys are ours, but never let one escape the folder
        raise ValueError("Bad storage key.")
    return path


def _s3() -> Any:
    import boto3  # imported lazily: development never needs it

    return boto3.client("s3", region_name=settings.aws_region)


def save(data: bytes, content_type: str, prefix: str) -> str:
    key = f"{prefix}/{secrets.token_urlsafe(24)}.{EXTENSIONS.get(content_type, 'bin')}"
    if settings.storage_backend == "s3":
        _s3().put_object(Bucket=settings.s3_bucket, Key=key, Body=data, ContentType=content_type)
    else:
        path = _local(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return key


def load(key: str) -> bytes:
    if settings.storage_backend == "s3":
        body: bytes = _s3().get_object(Bucket=settings.s3_bucket, Key=key)["Body"].read()
        return body
    return _local(key).read_bytes()


def delete(key: str) -> None:
    if settings.storage_backend == "s3":
        _s3().delete_object(Bucket=settings.s3_bucket, Key=key)
    else:
        _local(key).unlink(missing_ok=True)


def presigned_url(key: str, filename: str) -> str | None:
    """A 5-minute S3 link, or None in local mode (the caller serves the bytes itself)."""
    if settings.storage_backend != "s3":
        return None
    url: str = _s3().generate_presigned_url(
        "get_object",
        Params={
            "Bucket": settings.s3_bucket,
            "Key": key,
            "ResponseContentDisposition": f"inline; filename*=UTF-8''{quote(filename)}",
        },
        ExpiresIn=300,
    )
    return url
