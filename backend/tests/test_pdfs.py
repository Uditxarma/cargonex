"""Real PDFs: every document, with and without the company logo, checked by reading the PDF.

Needs WeasyPrint's system libraries (the Docker image has them); skipped elsewhere. Set
PDF_OUT=<folder> to also save the files for a visual check.
"""

import io
import os
import struct
import zlib
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.models.company import Company
from tests.conftest import login, make_company, make_user, requires_pdf
from tests.factories import API, carrier, create_load, driver_and_truck, make_lists, move


def png(width: int = 120, height: int = 40) -> bytes:
    """A real PNG (teal block) without needing Pillow."""
    row = b"\x00" + bytes([13, 148, 136]) * width
    raw = zlib.compress(row * height)

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", raw)
            + chunk(b"IEND", b""))  # fmt: skip


def read(pdf: bytes, name: str) -> tuple[str, int, int]:
    """(all text, pages, images on page 1); saves the file when PDF_OUT is set."""
    assert pdf.startswith(b"%PDF"), name
    if out := os.environ.get("PDF_OUT"):
        Path(out).mkdir(parents=True, exist_ok=True)
        (Path(out) / f"{name}.pdf").write_bytes(pdf)
    reader = PdfReader(io.BytesIO(pdf))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    return text, len(reader.pages), len(reader.pages[0].images)


def _documents(client: TestClient, company: Company) -> dict[str, bytes]:
    """Every PDF the app makes, for one carrier load and one driver load."""
    lists = make_lists(company, None)
    by_carrier = create_load(client, lists, assignment_type="carrier",
                             carrier_id=carrier(company, name="Sahara Haulage"),
                             carr_rate_cents=250_000, customer_ref="PO-77")  # fmt: skip
    driver: dict[str, Any] = driver_and_truck(company)
    by_driver = create_load(client, lists, **driver)
    for to in ("dispatched", "on_route", "delivered", "to_invoice"):
        by_driver = move(client, by_driver, to)
    invoice = client.post(f"{API}/invoices", json={"load_ids": [by_driver["id"]]}).json()

    def get(url: str) -> bytes:
        r = client.get(url)
        assert r.status_code == 200, (url, r.text)
        assert r.headers["content-type"] == "application/pdf"
        data: bytes = r.content
        return data

    docs = f"{API}/loads/{by_carrier['id']}/documents"
    return {
        "ratecon": get(f"{docs}/ratecon.pdf"),
        "bol": get(f"{docs}/bol.pdf"),
        "invoice_draft": get(f"{docs}/invoice.pdf"),
        "driver_sheet": get(f"{API}/loads/{by_driver['id']}/documents/driver-sheet.pdf"),
        "invoice": get(f"{API}/invoices/{invoice['id']}.pdf"),
    }


def _admin(client: TestClient) -> Company:
    company = make_company()
    make_user("a@x.com", "admin", company=company)
    login(client, "a@x.com")
    # City without state/postal code: the header must not print "None".
    r = client.patch(f"{API}/settings", json={
        "name": "Gulf Star Logistics", "city": "Dubai", "state": "", "phone": "+971 4 555 0142",
        "invoice_note": "Bank: Emirates NBD, IBAN AE07 0331 2345 6789 0123 456",
    })  # fmt: skip
    assert r.status_code == 200, r.text
    return company


def _check(texts: dict[str, Any]) -> None:
    for name, (text, pages, _) in texts.items():
        assert pages >= 1, name
        assert "Gulf Star Logistics" in text, name
        assert "None" not in text, (name, text)
        assert "$" not in text, (name, text)
    for name in ("ratecon", "invoice_draft", "invoice", "driver_sheet"):
        assert "AED" in texts[name][0], name
    assert "AED" not in texts["bol"][0]  # a BOL carries no money
    assert "2,500.00" in texts["ratecon"][0]  # the carrier's pay
    assert "12,400.00" not in texts["ratecon"][0]  # never the customer's rate
    assert "12,400.00" in texts["invoice_draft"][0] and "DRAFT" in texts["invoice_draft"][0]
    assert "5001" in texts["invoice"][0] and "Emirates NBD" in texts["invoice"][0]
    assert "PO-77" in texts["invoice_draft"][0]


@requires_pdf
def test_every_document_without_a_logo(client: TestClient) -> None:
    company = _admin(client)
    texts = {
        name: read(pdf, f"{name}-no-logo") for name, pdf in _documents(client, company).items()
    }
    _check(texts)
    assert all(images == 0 for _, _, images in texts.values())


@requires_pdf
def test_every_document_with_a_logo(client: TestClient) -> None:
    company = _admin(client)
    bad = client.post(f"{API}/settings/logo",
                      files={"file": ("logo.txt", b"not an image", "text/plain")})  # fmt: skip
    assert bad.status_code == 400
    r = client.post(f"{API}/settings/logo", files={"file": ("logo.png", png(), "image/png")})
    assert r.status_code == 200 and r.json()["has_logo"] is True
    logo = client.get(f"{API}/settings/logo")
    assert logo.headers["content-type"] == "image/png" and logo.content == png()

    texts = {name: read(pdf, f"{name}-logo") for name, pdf in _documents(client, company).items()}
    _check(texts)
    assert all(images == 1 for _, _, images in texts.values()), {k: v[2] for k, v in texts.items()}


def test_pdf_engine_missing_is_a_clear_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import builtins

    real_import = builtins.__import__

    def no_weasyprint(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "weasyprint":
            raise OSError("cannot load library 'libgobject-2.0-0'")
        return real_import(name, *args, **kwargs)

    company = _admin(client)
    load = create_load(client, make_lists(company, None))
    monkeypatch.setattr(builtins, "__import__", no_weasyprint)
    r = client.get(f"{API}/loads/{load['id']}/documents/bol.pdf")
    assert r.status_code == 503 and "PDF engine" in r.json()["detail"]
