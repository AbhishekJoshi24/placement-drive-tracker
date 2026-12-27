import unittest
from unittest.mock import patch

from app.reminders import send_confirmation, send_reminder


class ReminderEmailTests(unittest.TestCase):
    @patch("app.reminders.SMTP")
    def test_confirmation_email_explains_both_schedule_dates(self, smtp_factory) -> None:
        smtp = smtp_factory.return_value.__enter__.return_value

        with (
            patch("app.reminders.settings.smtp_host", "smtp.example.com"),
            patch("app.reminders.settings.smtp_port", 587),
            patch("app.reminders.settings.smtp_starttls", True),
            patch("app.reminders.settings.smtp_username", "student@example.com"),
            patch("app.reminders.settings.smtp_password", "test-app-password"),
        ):
            send_confirmation(
                "student@example.com",
                "Aanya",
                "Northstar",
                "Analyst",
                "2027-02-15",
                "2027-02-14T09:00:00+00:00",
            )

        message = smtp.send_message.call_args.args[0]
        self.assertEqual(message["Subject"], "Reminder scheduled: Northstar")
        self.assertEqual(message["To"], "student@example.com")
        self.assertIn("2027-02-15", message.get_content())
        self.assertIn("14 Feb 2027 at 09:00 AM UTC", message.get_content())
        smtp.starttls.assert_called_once()
        smtp.login.assert_called_once_with("student@example.com", "test-app-password")

    @patch("app.reminders.SMTP")
    def test_local_mailpit_delivery_does_not_require_starttls(self, smtp_factory) -> None:
        smtp = smtp_factory.return_value.__enter__.return_value

        with (
            patch("app.reminders.settings.smtp_host", "mailpit"),
            patch("app.reminders.settings.smtp_port", 1025),
            patch("app.reminders.settings.smtp_starttls", False),
            patch("app.reminders.settings.smtp_username", ""),
        ):
            send_reminder(
                "student@example.com", "Aanya", "Northstar", "Analyst", "2027-02-15"
            )

        smtp.starttls.assert_not_called()
        smtp.send_message.assert_called_once()

    @patch("app.reminders.SMTP")
    def test_authenticated_smtp_requires_starttls(self, smtp_factory) -> None:
        with (
            patch("app.reminders.settings.smtp_host", "smtp.example.com"),
            patch("app.reminders.settings.smtp_port", 587),
            patch("app.reminders.settings.smtp_starttls", False),
            patch("app.reminders.settings.smtp_username", "student"),
            self.assertRaisesRegex(RuntimeError, "SMTP_STARTTLS"),
        ):
            send_reminder(
                "student@example.com", "Aanya", "Northstar", "Analyst", "2027-02-15"
            )

        smtp_factory.return_value.__enter__.return_value.login.assert_not_called()


if __name__ == "__main__":
    unittest.main()
