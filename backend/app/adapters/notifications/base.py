import logging
import smtplib
from abc import ABC, abstractmethod
from email.message import EmailMessage
from functools import lru_cache

from app.core.config import get_settings

log = logging.getLogger("notifications")


class NotificationProvider(ABC):
    key = "base"

    @abstractmethod
    def send_email(self, to: str, subject: str, body: str) -> None: ...


class ConsoleNotifier(NotificationProvider):
    """Development provider: writes messages to the server log instead of sending."""
    key = "console"
    outbox: list[dict] = []

    def send_email(self, to, subject, body):
        ConsoleNotifier.outbox.append({"to": to, "subject": subject, "body": body})
        log.warning("EMAIL (console provider) to=%s subject=%s\n%s", to, subject, body)


class SMTPNotifier(NotificationProvider):
    key = "smtp"

    def send_email(self, to, subject, body):
        s = get_settings()
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject
        msg.set_content(body)
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)


@lru_cache
def get_notifier() -> NotificationProvider:
    return SMTPNotifier() if get_settings().notification_provider == "smtp" else ConsoleNotifier()
