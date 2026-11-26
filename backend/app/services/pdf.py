"""Jinja2 HTML -> PDF with WeasyPrint. Every document extends templates/base.html.

render_html() is separate from to_pdf() so tests can check what a document says without
needing WeasyPrint's system libraries.
"""

import base64
from datetime import date, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.orm import Session

from app.services import rates, storage
from app.services.numbering import get_settings
from app.services.status import LABELS

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"

env = Environment(
    loader=FileSystemLoader(TEMPLATES),
    autoescape=select_autoescape(["html"]),
    trim_blocks=True,
    lstrip_blocks=True,
)
env.filters["money"] = rates.dollars
env.filters["date"] = lambda d: d.strftime("%b %d, %Y") if isinstance(d, date | datetime) else ""
env.filters["time"] = lambda t: t.strftime("%H:%M") if t else ""
env.filters["status"] = lambda s: LABELS.get(s, s)


def company_context(db: Session) -> dict[str, Any]:
    """Company details and logo for every document's header and footer."""
    s = get_settings(db)
    logo = None
    if s.logo_file_key:
        try:
            data = storage.load(s.logo_file_key)
            mime = storage.sniff(data) or "image/png"
            logo = f"data:{mime};base64,{base64.b64encode(data).decode()}"
        except OSError:
            logo = None  # a missing logo file must never stop a document
    return {"company": s, "logo": logo, "generated_at": datetime.now()}


def render_html(template: str, db: Session, **context: Any) -> str:
    return env.get_template(template).render(**company_context(db), **context)


def to_pdf(html: str) -> bytes:
    from weasyprint import HTML  # lazy: needs pango; tests that only render HTML skip it

    pdf: bytes = HTML(string=html, base_url=str(TEMPLATES)).write_pdf()
    return pdf
