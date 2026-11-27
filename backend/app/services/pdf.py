"""Jinja2 HTML -> PDF with WeasyPrint. Every document extends templates/base.html.

render_html() is separate from to_pdf() so tests can check what a document says without
needing WeasyPrint's system libraries.
"""

import base64
from datetime import date, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.models.company import Company
from app.services import rates, storage
from app.services.status import LABELS

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"


def _blank_none(value: Any) -> Any:
    return "" if value is None else value  # an empty field prints nothing, never "None"


def _place(obj: Any) -> str:
    """'Dubai, DU 12345' from whatever address parts are filled in."""
    parts = [getattr(obj, k, None) for k in ("city", "state", "postal_code")]
    return ", ".join(str(p).strip() for p in parts if p and str(p).strip())


env = Environment(
    loader=FileSystemLoader(TEMPLATES),
    autoescape=select_autoescape(["html"]),
    trim_blocks=True,
    lstrip_blocks=True,
    finalize=_blank_none,
)
env.filters["place"] = _place
env.filters["money"] = rates.money_text
env.filters["date"] = lambda d: d.strftime("%b %d, %Y") if isinstance(d, date | datetime) else ""
env.filters["time"] = lambda t: t.strftime("%H:%M") if t else ""
env.filters["status"] = lambda s: LABELS.get(s, s)


def company_context(company: Company) -> dict[str, Any]:
    """Company details and logo for every document's header and footer."""
    logo = None
    if company.logo_file_key:
        try:
            data = storage.load(company.logo_file_key)
            mime = storage.sniff(data) or "image/png"
            logo = f"data:{mime};base64,{base64.b64encode(data).decode()}"
        except OSError:
            logo = None  # a missing logo file must never stop a document
    return {"company": company, "logo": logo, "generated_at": datetime.now()}


def render_html(template: str, company: Company, **context: Any) -> str:
    return env.get_template(template).render(**company_context(company), **context)


def to_pdf(html: str) -> bytes:
    try:
        from weasyprint import HTML  # lazy: needs pango; tests that only render HTML skip it
    except OSError:  # pango/GTK missing on this server (e.g. Windows without GTK)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "PDFs cannot be created on this server: the PDF engine's system libraries are "
            "missing. They are included in the Docker image.",
        ) from None
    pdf: bytes = HTML(string=html, base_url=str(TEMPLATES)).write_pdf()
    return pdf
