"""Outgoing email over SMTP (AWS SES SMTP in production). Without SMTP_HOST the email is
logged instead, so development and demos never fail on mail."""

import logging
import smtplib
from email.message import EmailMessage

from app.config import settings

log = logging.getLogger("cargonex.email")

Attachment = tuple[str, bytes, str]  # (filename, data, mime type)


def send(
    to: list[str],
    cc: list[str],
    subject: str,
    body: str,
    reply_to: str | None,
    attachments: list[Attachment] | None = None,
) -> bool:
    """True when handed to the SMTP server, False when only logged."""
    msg = EmailMessage()
    msg["From"] = settings.mail_from or "no-reply@localhost"
    msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    if reply_to:
        msg["Reply-To"] = reply_to
    msg["Subject"] = subject
    msg.set_content(body)
    for name, data, mime in attachments or []:
        maintype, _, subtype = mime.partition("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)

    if not settings.smtp_host:
        log.warning(
            "SMTP not configured; email not sent. To=%s Cc=%s Subject=%s Attachments=%s",
            to, cc, subject, [a[0] for a in attachments or []],
        )  # fmt: skip
        return False

    smtp_cls = smtplib.SMTP_SSL if settings.smtp_port == 465 else smtplib.SMTP
    with smtp_cls(settings.smtp_host, settings.smtp_port, timeout=30) as smtp:
        if smtp_cls is smtplib.SMTP:
            smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(msg)
    return True
