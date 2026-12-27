from datetime import datetime, timezone
from email.message import EmailMessage
from smtplib import SMTP, SMTPException

from app.config import settings


def _send_email(email: str, subject: str, body: str) -> None:
    if not settings.smtp_host:
        raise RuntimeError("SMTP_HOST must be configured to send reminder emails.")

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.mail_from
    message["To"] = email
    message.set_content(body)

    with SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        if settings.smtp_starttls:
            smtp.starttls()
        if settings.smtp_username:
            if not settings.smtp_starttls:
                raise RuntimeError("SMTP_STARTTLS must be enabled when using SMTP credentials.")
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)


def send_confirmation(
    email: str,
    full_name: str,
    company: str,
    role: str,
    deadline: str,
    scheduled_for: str,
) -> None:
    scheduled_at = datetime.fromisoformat(scheduled_for).astimezone(timezone.utc)
    scheduled_label = scheduled_at.strftime("%d %b %Y at %I:%M %p UTC")
    _send_email(
        email,
        f"Reminder scheduled: {company}",
        f"Hi {full_name},\n\n"
        f"Your reminder for {company} — {role} is scheduled for {scheduled_label}.\n"
        f"The application deadline is {deadline}. We'll send you another reminder then.\n",
    )


def send_reminder(
    email: str, full_name: str, company: str, role: str, deadline: str
) -> None:
    _send_email(
        email,
        f"Application deadline tomorrow: {company}",
        f"Hi {full_name},\n\n"
        f"Your application deadline for {company} — {role} is {deadline}.\n"
        "Open Placement Drive Tracker to review the drive and apply.\n",
    )
