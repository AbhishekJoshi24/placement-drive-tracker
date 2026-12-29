import unittest
from datetime import date, datetime, time, timedelta, timezone
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import main
from app.chatbot import GeminiNotConfiguredError, GeminiReply
from app.database import Base
from app.models import CompanyApplication, Drive, LoginEvent, User
from app.schemas import (
    AddApplicationAction,
    AdminDriveCreate,
    AdminDriveUpdate,
    ChatActionRequest,
    ChatMessage,
    ChatRequest,
    CompanyApplicationCreate,
    CompanyApplicationUpdate,
    CredentialUpdate,
    DeleteApplicationAction,
    ListDrivesAction,
    LoginRequest,
    ProfileUpdate,
    RegisterRequest,
    UpdateApplicationAction,
)


class MemoryCache:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def setex(self, key: str, _ttl: int, value: str) -> None:
        self.values[key] = value


class MemoryPipeline:
    def __init__(self, events: dict) -> None:
        self.events = events

    def execute(self) -> None:
        self.events["pipeline_executed"] = True


class MemoryQueueConnection:
    def __init__(self, events: dict) -> None:
        self.events = events

    def pipeline(self) -> MemoryPipeline:
        return MemoryPipeline(self.events)


class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def create_student(self) -> User:
        request = RegisterRequest(
            email="STUDENT@EXAMPLE.COM",
            full_name="  Aanya Sharma  ",
            batch=2027,
            cgpa=8.0,
            password="strong-password",
        )
        main.register(request, self.db)
        return self.db.query(main.User).filter_by(email="student@example.com").one()

    def test_registration_normalizes_email_and_hashes_password(self) -> None:
        user = self.create_student()

        self.assertEqual(user.full_name, "Aanya Sharma")
        self.assertNotEqual(user.password_hash, "strong-password")
        self.assertTrue(main.verify_password("strong-password", user.password_hash))

    def test_duplicate_registration_returns_conflict(self) -> None:
        self.create_student()

        with self.assertRaises(HTTPException) as caught:
            main.register(
                RegisterRequest(
                    email="student@example.com",
                    full_name="Another Student",
                    batch=2027,
                    cgpa=8.0,
                    password="another-password",
                ),
                self.db,
            )

        self.assertEqual(caught.exception.status_code, 409)

    def test_login_rejects_incorrect_password(self) -> None:
        user = self.create_student()

        with self.assertRaises(HTTPException) as caught:
            main.login(
                LoginRequest(email="student@example.com", password="wrong-password"),
                self.db,
            )

        self.assertEqual(caught.exception.status_code, 401)
        self.assertEqual(
            self.db.query(LoginEvent).filter_by(user_id=user.id).count(), 0
        )

    def test_successful_login_is_saved_to_user_scoped_history(self) -> None:
        user = self.create_student()
        main.login(
            LoginRequest(email="student@example.com", password="strong-password"),
            self.db,
        )
        other_user = User(
            email="another@example.com",
            full_name="Another Student",
            batch=2027,
            cgpa=8.0,
            password_hash="hashed",
        )
        self.db.add(other_user)
        self.db.commit()

        history = main.get_login_history(user, self.db)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0].user_id, user.id)
        self.assertIsNotNone(history[0].logged_in_at)
        self.assertEqual(main.get_login_history(other_user, self.db), [])

    def test_profile_does_not_accept_null_values(self) -> None:
        user = self.create_student()

        with self.assertRaises(HTTPException) as caught:
            main.update_profile(ProfileUpdate(cgpa=None), user, self.db)

        self.assertEqual(caught.exception.status_code, 422)

    def test_account_credentials_require_the_current_password(self) -> None:
        user = self.create_student()

        with self.assertRaises(HTTPException) as caught:
            main.update_credentials(
                CredentialUpdate(
                    current_password="wrong-password",
                    new_password="replacement-password",
                ),
                user,
                self.db,
            )

        self.assertEqual(caught.exception.status_code, 401)
        self.assertTrue(main.verify_password("strong-password", user.password_hash))

    def test_user_can_change_login_email_and_password(self) -> None:
        user = self.create_student()

        updated = main.update_credentials(
            CredentialUpdate(
                current_password="strong-password",
                email="NEW-LOGIN@example.com",
                new_password="replacement-password",
            ),
            user,
            self.db,
        )

        self.assertEqual(updated.email, "new-login@example.com")
        self.assertTrue(main.verify_password("replacement-password", user.password_hash))
        self.assertFalse(main.verify_password("strong-password", user.password_hash))

    def test_admin_cannot_change_login_to_non_allowlisted_email(self) -> None:
        admin = User(
            email="admin@example.com",
            full_name="Placement Admin",
            batch=2027,
            cgpa=8.0,
            password_hash=main.hash_password("strong-password"),
        )
        self.db.add(admin)
        self.db.commit()

        with patch.object(main.settings, "admin_emails", "admin@example.com"):
            with self.assertRaises(HTTPException) as caught:
                main.update_credentials(
                    CredentialUpdate(
                        current_password="strong-password",
                        email="new-admin@example.com",
                    ),
                    admin,
                    self.db,
                )

        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(admin.email, "admin@example.com")
        with patch.object(
            main.settings, "admin_emails", "admin@example.com,new-admin@example.com"
        ):
            updated = main.update_credentials(
                CredentialUpdate(
                    current_password="strong-password",
                    email="new-admin@example.com",
                ),
                admin,
                self.db,
            )

        self.assertEqual(updated.email, "new-admin@example.com")
        self.assertEqual(updated.role, "admin")

    def test_company_application_is_saved_and_progress_can_be_updated(self) -> None:
        user = self.create_student()
        request = CompanyApplicationCreate(
            company="  Example Co  ",
            role="  Software Engineer  ",
            applied_via="  Naukri  ",
        )

        application = main.create_application(request, user, self.db)
        application = main.update_application(
            application.id,
            CompanyApplicationUpdate(
                current_stage="Technical round", note="  Interview scheduled  "
            ),
            user,
            self.db,
        )

        self.assertEqual(application.company, "Example Co")
        self.assertEqual(application.role, "Software Engineer")
        self.assertEqual(application.applied_via, "Naukri")
        self.assertEqual(application.current_stage, "Technical round")
        self.assertEqual(application.note, "Interview scheduled")
        self.assertEqual(
            main.list_applications(user, self.db),
            [self.db.get(CompanyApplication, application.id)],
        )

    def test_company_application_is_private_to_its_owner(self) -> None:
        owner = self.create_student()
        application = main.create_application(
            CompanyApplicationCreate(company="Private Co"), owner, self.db
        )
        another_user = User(
            email="another@example.com",
            full_name="Another Student",
            batch=2027,
            cgpa=8.0,
            password_hash="hashed",
        )
        self.db.add(another_user)
        self.db.commit()

        self.assertEqual(main.list_applications(another_user, self.db), [])
        with self.assertRaises(HTTPException) as caught:
            main.update_application(
                application.id,
                CompanyApplicationUpdate(current_stage="Offer"),
                another_user,
                self.db,
            )

        self.assertEqual(caught.exception.status_code, 404)

    def test_chat_addition_waits_for_confirmation_and_uses_private_data(self) -> None:
        user = self.create_student()
        proposed_action = AddApplicationAction(
            type="add_application", company="Acme Robotics", role="Engineer"
        )
        request = ChatRequest(
            messages=[ChatMessage(role="user", content="Add Acme Robotics")]
        )

        with patch.object(
            main,
            "generate_gemini_reply",
            return_value=GeminiReply("I can add Acme Robotics.", proposed_action),
        ) as assistant:
            reply = main.chat(request, user, self.db)

        self.assertEqual(reply.pending_action, proposed_action)
        self.assertEqual(main.list_applications(user, self.db), [])
        context = assistant.call_args.args[1]
        self.assertNotIn(user.email, repr(context))
        self.assertNotIn(user.full_name, repr(context))

        saved = main.confirm_chat_action(
            ChatActionRequest(action=reply.pending_action), user, self.db
        )
        self.assertEqual(saved.application.company, "Acme Robotics")
        self.assertEqual(saved.application.current_stage, "Resume submitted")

    def test_chat_lists_database_drives(self) -> None:
        user = self.create_student()
        self.db.add(
            Drive(
                company="Example Drive",
                role="Engineer",
                description="A current placement role.",
                min_cgpa=7.0,
                eligible_batches=[2027],
                deadline=date(2027, 3, 1),
                package_lpa=8.0,
                active=True,
            )
        )
        self.db.commit()
        request = ChatRequest(
            messages=[ChatMessage(role="user", content="List the current jobs")]
        )

        with (
            patch.object(
                main,
                "generate_gemini_reply",
                return_value=GeminiReply("", ListDrivesAction(type="list_drives")),
            ),
            patch.object(main.settings, "redis_enabled", False),
        ):
            reply = main.chat(request, user, self.db)

        self.assertEqual([drive.company for drive in reply.drives], ["Example Drive"])

    def test_chat_reports_missing_gemini_configuration(self) -> None:
        user = self.create_student()
        request = ChatRequest(
            messages=[ChatMessage(role="user", content="Can you help me?")]
        )

        with patch.object(
            main,
            "generate_gemini_reply",
            side_effect=GeminiNotConfiguredError,
        ), self.assertRaises(HTTPException) as caught:
            main.chat(request, user, self.db)

        self.assertEqual(caught.exception.status_code, 503)
        self.assertIn("GEMINI_API_KEY", caught.exception.detail)

    def test_chat_cannot_propose_updates_to_another_users_tracker(self) -> None:
        owner = self.create_student()
        application = main.create_application(
            CompanyApplicationCreate(company="Private Co"), owner, self.db
        )
        other_user = User(
            email="other@example.com",
            full_name="Other Student",
            batch=2027,
            cgpa=8.0,
            password_hash="hashed",
        )
        self.db.add(other_user)
        self.db.commit()
        action = UpdateApplicationAction(
            type="update_application",
            application_id=application.id,
            current_stage="Offer",
        )
        request = ChatRequest(
            messages=[ChatMessage(role="user", content="Update the application")]
        )

        with patch.object(
            main,
            "generate_gemini_reply",
            return_value=GeminiReply("I can update this application.", action),
        ):
            reply = main.chat(request, other_user, self.db)

        self.assertIsNone(reply.pending_action)
        self.assertEqual(application.current_stage, "Resume submitted")
        with self.assertRaises(HTTPException) as caught:
            main.confirm_chat_action(
                ChatActionRequest(action=action), other_user, self.db
            )
        self.assertEqual(caught.exception.status_code, 404)

    def test_chat_deletion_waits_for_confirmation(self) -> None:
        user = self.create_student()
        application = main.create_application(
            CompanyApplicationCreate(company="saas", role="Gen ai"), user, self.db
        )
        action = DeleteApplicationAction(
            type="delete_application", application_id=application.id
        )
        request = ChatRequest(
            messages=[
                ChatMessage(role="user", content="Delete saas from my tracker")
            ]
        )

        with patch.object(
            main,
            "generate_gemini_reply",
            return_value=GeminiReply("I can remove saas.", action),
        ):
            reply = main.chat(request, user, self.db)

        self.assertEqual(reply.pending_action, action)
        self.assertEqual(main.list_applications(user, self.db), [application])

        deleted = main.confirm_chat_action(
            ChatActionRequest(action=action), user, self.db
        )
        self.assertIsNone(deleted.application)
        self.assertEqual(deleted.message, "saas was removed from your tracker.")
        self.assertEqual(main.list_applications(user, self.db), [])

    def test_clear_delete_command_proposes_confirmation_without_gemini(self) -> None:
        user = self.create_student()
        application = main.create_application(
            CompanyApplicationCreate(company="saas", role="Gen ai"), user, self.db
        )
        request = ChatRequest(
            messages=[
                ChatMessage(
                    role="user",
                    content="Delete the saas application from my tracker.",
                )
            ]
        )

        with patch.object(
            main,
            "generate_gemini_reply",
            side_effect=AssertionError(
                "Explicit delete commands should not need Gemini."
            ),
        ):
            reply = main.chat(request, user, self.db)

        self.assertEqual(
            reply.pending_action,
            DeleteApplicationAction(
                type="delete_application", application_id=application.id
            ),
        )
        self.assertEqual(main.list_applications(user, self.db), [application])

    def test_chat_cannot_delete_another_users_application(self) -> None:
        owner = self.create_student()
        application = main.create_application(
            CompanyApplicationCreate(company="Private Co"), owner, self.db
        )
        other_user = User(
            email="other@example.com",
            full_name="Other Student",
            batch=2027,
            cgpa=8.0,
            password_hash="hashed",
        )
        self.db.add(other_user)
        self.db.commit()
        action = DeleteApplicationAction(
            type="delete_application", application_id=application.id
        )
        request = ChatRequest(
            messages=[
                ChatMessage(role="user", content="Delete that application")
            ]
        )

        with patch.object(
            main,
            "generate_gemini_reply",
            return_value=GeminiReply("I can remove that application.", action),
        ):
            reply = main.chat(request, other_user, self.db)

        self.assertIsNone(reply.pending_action)
        with self.assertRaises(HTTPException) as caught:
            main.confirm_chat_action(
                ChatActionRequest(action=action), other_user, self.db
            )
        self.assertEqual(caught.exception.status_code, 404)
        self.assertEqual(main.list_applications(owner, self.db), [application])

    def test_student_analytics_uses_stage_history_and_optional_ctc(self) -> None:
        user = self.create_student()
        advanced = main.create_application(
            CompanyApplicationCreate(
                company="Advanced Co",
                role="Engineer",
                expected_ctc_lpa=12.0,
            ),
            user,
            self.db,
        )
        rejected = main.create_application(
            CompanyApplicationCreate(company="Rejected Co"), user, self.db
        )
        main.update_application(
            advanced.id,
            CompanyApplicationUpdate(current_stage="Online assessment"),
            user,
            self.db,
        )
        main.update_application(
            rejected.id,
            CompanyApplicationUpdate(current_stage="Rejected"),
            user,
            self.db,
        )

        result = main.get_analytics(user, self.db)

        self.assertEqual(result.total_applications, 2)
        self.assertEqual(result.responded_applications, 2)
        self.assertEqual(result.response_rate, 100)
        self.assertEqual(result.average_ctc_lpa, 12)
        self.assertEqual(result.applications_with_ctc, 1)
        self.assertEqual(
            [(stage.stage, stage.reached) for stage in result.funnel],
            [
                ("Resume submitted", 2),
                ("Resume shortlisted", 1),
                ("Online assessment", 1),
                ("Technical round", 0),
                ("HR round", 0),
                ("Offer", 0),
            ],
        )

    def test_admin_can_post_drive_and_students_get_persistent_alerts(self) -> None:
        admin_request = RegisterRequest(
            email="admin@example.com",
            full_name="TPO Admin",
            batch=2027,
            cgpa=8.0,
            password="strong-password",
        )
        main.register(admin_request, self.db)
        admin = self.db.query(User).filter_by(email="admin@example.com").one()
        student = self.create_student()
        drive_request = AdminDriveCreate(
            company="New Company",
            role="Analyst",
            description="A new campus role.",
            min_cgpa=7.0,
            eligible_batches=[2027, 2028],
            deadline=date(2027, 6, 1),
            package_lpa=9.5,
        )

        with patch.object(main.settings, "admin_emails", " ADMIN@example.com "):
            drive = main.create_admin_drive(drive_request, admin, self.db)
            notifications = main.get_notifications(student, self.db)

        self.assertTrue(drive.active)
        self.assertEqual(drive.created_by_user_id, admin.id)
        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0].company, "New Company")
        self.assertIsNone(notifications[0].read_at)

    def test_student_is_rejected_by_admin_access_dependency(self) -> None:
        student = self.create_student()

        with patch.object(main.settings, "admin_emails", "admin@example.com"):
            with self.assertRaises(HTTPException) as caught:
                main.require_admin(student)

        self.assertEqual(caught.exception.status_code, 403)

    def test_allowlisted_admin_email_cannot_be_claimed_by_new_signup(self) -> None:
        request = RegisterRequest(
            email="admin@example.com",
            full_name="Placement Admin",
            batch=2027,
            cgpa=8.0,
            password="strong-password",
        )

        with patch.object(main.settings, "admin_emails", "admin@example.com"):
            with self.assertRaises(HTTPException) as caught:
                main.register(request, self.db)

        self.assertEqual(caught.exception.status_code, 403)
        self.assertIsNone(self.db.query(User).filter_by(email=request.email).first())

    def test_admin_drive_update_rejects_null_non_nullable_fields(self) -> None:
        with self.assertRaises(ValidationError):
            main.AdminDriveUpdate(company=None)

        self.assertIsNone(main.AdminDriveUpdate(package_lpa=None).package_lpa)

    def test_admin_drive_edit_invalidates_cached_student_catalog(self) -> None:
        student = self.create_student()
        admin = User(
            email="admin@example.com",
            full_name="Placement Admin",
            batch=2027,
            cgpa=8.0,
            password_hash="hashed",
        )
        self.db.add(admin)
        self.db.commit()
        cache = MemoryCache()
        request = AdminDriveCreate(
            company="New Company",
            role="Analyst",
            description="A new campus role.",
            min_cgpa=7.0,
            deadline=date(2027, 6, 1),
        )

        with (
            patch.object(main.settings, "admin_emails", "admin@example.com"),
            patch.object(main.settings, "redis_enabled", True),
            patch.object(main, "redis_client", cache),
        ):
            drive = main.create_admin_drive(request, admin, self.db)
            main.list_drives(student, self.db)
            main.update_admin_drive(
                drive.id, AdminDriveUpdate(active=False), admin, self.db
            )
            main.list_drives(student, self.db)

        self.assertEqual(len(cache.values), 2)

    def test_notifications_cannot_be_read_by_another_user(self) -> None:
        admin_request = RegisterRequest(
            email="admin@example.com",
            full_name="TPO Admin",
            batch=2027,
            cgpa=8.0,
            password="strong-password",
        )
        main.register(admin_request, self.db)
        admin = self.db.query(User).filter_by(email="admin@example.com").one()
        owner = self.create_student()
        other_user = User(
            email="other@example.com",
            full_name="Other Student",
            batch=2027,
            cgpa=8.0,
            password_hash="hashed",
        )
        self.db.add(other_user)
        self.db.commit()
        request = AdminDriveCreate(
            company="New Company",
            role="Analyst",
            description="A new campus role.",
            min_cgpa=7.0,
            deadline=date(2027, 6, 1),
        )

        with patch.object(main.settings, "admin_emails", "admin@example.com"):
            main.create_admin_drive(request, admin, self.db)
            notification = main.get_notifications(owner, self.db)[0]
            with self.assertRaises(HTTPException) as caught:
                main.mark_notification_read(notification.id, other_user, self.db)

        self.assertEqual(caught.exception.status_code, 404)

    def test_reminder_requires_email_configuration(self) -> None:
        user = self.create_student()
        drive = Drive(
            company="Example Co",
            role="Engineer",
            description="A sample role.",
            min_cgpa=7.5,
            eligible_batches=[2027],
            deadline=date(2027, 3, 1),
            package_lpa=8.0,
            active=True,
        )
        self.db.add(drive)
        self.db.commit()

        with patch.object(main.settings, "smtp_host", ""), self.assertRaises(
            HTTPException
        ) as caught:
            main.create_reminder(drive.id, user, self.db)

        self.assertEqual(caught.exception.status_code, 503)

    def test_reminder_is_scheduled_for_the_day_before(self) -> None:
        user = self.create_student()
        deadline = date.today() + timedelta(days=3)
        drive = Drive(
            company="Example Co",
            role="Engineer",
            description="A sample role.",
            min_cgpa=7.5,
            eligible_batches=[2027],
            deadline=deadline,
            package_lpa=8.0,
            active=True,
        )
        self.db.add(drive)
        self.db.commit()
        queued: dict = {"immediate": []}
        queue_connection = MemoryQueueConnection(queued)

        class QueueStub:
            def __init__(self, _name, connection) -> None:
                queued["connection"] = connection

            def enqueue(self, task, *args, **kwargs) -> None:
                queued["immediate"].append(
                    {"task": task, "args": args, "kwargs": kwargs}
                )

            def enqueue_at(self, scheduled_for, _task, *args, **kwargs) -> None:
                queued.update(
                    scheduled_for=scheduled_for,
                    scheduled_args=args,
                    scheduled_kwargs=kwargs,
                )

        with (
            patch.object(main.settings, "smtp_host", "mail.example"),
            patch.object(main, "Queue", QueueStub),
            patch.object(main, "queue_redis_client", queue_connection),
        ):
            result = main.create_reminder(drive.id, user, self.db)

        expected = datetime.combine(
            deadline - timedelta(days=1), time(hour=9), tzinfo=timezone.utc
        )
        self.assertEqual(result.scheduled_for, expected)
        self.assertEqual(result.confirmation_job_id, f"reminder-confirmation-{user.id}-{drive.id}")
        self.assertTrue(result.confirmation_queued)
        self.assertFalse(result.already_scheduled)
        self.assertEqual(queued["immediate"][0]["task"], "app.reminders.send_confirmation")
        self.assertEqual(
            queued["immediate"][0]["kwargs"]["job_id"], result.confirmation_job_id
        )
        self.assertEqual(
            queued["scheduled_kwargs"]["job_id"], f"reminder-{user.id}-{drive.id}"
        )
        self.assertEqual(queued["scheduled_args"][0], user.email)
        self.assertTrue(queued["pipeline_executed"])
        stored = self.db.query(main.Reminder).one()
        self.assertEqual(stored.confirmation_job_id, result.confirmation_job_id)
        self.assertIs(queued["connection"], queue_connection)

    def test_existing_reminder_queues_confirmation_once(self) -> None:
        user = self.create_student()
        deadline = date.today() + timedelta(days=3)
        drive = Drive(
            company="Example Co",
            role="Engineer",
            description="A sample role.",
            min_cgpa=7.5,
            eligible_batches=[2027],
            deadline=deadline,
            package_lpa=8.0,
            active=True,
        )
        reminder = main.Reminder(
            user_id=user.id,
            drive=drive,
            job_id=f"reminder-{user.id}-old",
            scheduled_for=datetime.combine(
                deadline - timedelta(days=1), time(hour=9), tzinfo=timezone.utc
            ),
        )
        self.db.add(reminder)
        self.db.commit()
        queued: dict = {"immediate": []}

        class QueueStub:
            def __init__(self, _name, connection) -> None:
                pass

            def enqueue(self, task, *args, **kwargs) -> None:
                queued["immediate"].append((task, args, kwargs))

        with (
            patch.object(main.settings, "smtp_host", "mail.example"),
            patch.object(main, "Queue", QueueStub),
            patch.object(
                main, "queue_redis_client", MemoryQueueConnection(queued)
            ),
        ):
            result = main.create_reminder(drive.id, user, self.db)

        self.assertTrue(result.already_scheduled)
        self.assertTrue(result.confirmation_queued)
        self.assertEqual(len(queued["immediate"]), 1)
        self.assertEqual(
            queued["immediate"][0][2]["job_id"],
            f"reminder-confirmation-{user.id}-{drive.id}",
        )
        self.assertEqual(self.db.query(main.Reminder).one().job_id, reminder.job_id)

    def test_confirmed_reminder_is_idempotent(self) -> None:
        user = self.create_student()
        deadline = date.today() + timedelta(days=3)
        drive = Drive(
            company="Example Co",
            role="Engineer",
            description="A sample role.",
            min_cgpa=7.5,
            eligible_batches=[2027],
            deadline=deadline,
            package_lpa=8.0,
            active=True,
        )
        confirmation_job_id = f"reminder-confirmation-{user.id}-{drive.id}"
        reminder = main.Reminder(
            user_id=user.id,
            drive=drive,
            job_id=f"reminder-{user.id}-{drive.id}",
            confirmation_job_id=confirmation_job_id,
            scheduled_for=datetime.combine(
                deadline - timedelta(days=1), time(hour=9), tzinfo=timezone.utc
            ),
        )
        self.db.add(reminder)
        self.db.commit()

        class QueueStub:
            def __init__(self, _name, connection) -> None:
                self.enqueue_called = False

            def enqueue(self, *_args, **_kwargs) -> None:
                self.enqueue_called = True

        with (
            patch.object(main.settings, "smtp_host", "mail.example"),
            patch.object(main, "Queue", QueueStub),
        ):
            result = main.create_reminder(drive.id, user, self.db)

        self.assertTrue(result.already_scheduled)
        self.assertFalse(result.confirmation_queued)
        self.assertEqual(result.confirmation_job_id, confirmation_job_id)

    def test_queue_redis_client_preserves_binary_responses(self) -> None:
        decode_responses = main.queue_redis_client.connection_pool.connection_kwargs.get(
            "decode_responses", False
        )

        self.assertFalse(decode_responses)

    def test_drive_results_are_cached_by_exact_cgpa(self) -> None:
        user = self.create_student()
        self.db.add(
            Drive(
                company="Example Co",
                role="Engineer",
                description="A sample role.",
                min_cgpa=7.5,
                eligible_batches=[2027],
                deadline=date(2027, 3, 1),
                package_lpa=8.0,
                active=True,
            )
        )
        self.db.commit()
        cache = MemoryCache()

        with patch.object(main, "redis_client", cache):
            first_result = main.list_drives(user, self.db)
            second_result = main.list_drives(user, self.db)

        self.assertTrue(first_result[0].eligible)
        self.assertEqual(first_result, second_result)
        self.assertEqual(len(cache.values), 1)

    def test_local_preview_lists_drives_without_redis(self) -> None:
        user = self.create_student()
        self.db.add(
            Drive(
                company="Example Co",
                role="Engineer",
                description="A sample role.",
                min_cgpa=7.5,
                eligible_batches=[2027],
                deadline=date(2027, 3, 1),
                package_lpa=8.0,
                active=True,
            )
        )
        self.db.commit()

        with patch.object(main.settings, "redis_enabled", False), patch.object(
            main, "redis_client", None
        ):
            result = main.list_drives(user, self.db)

        self.assertEqual(len(result), 1)
        self.assertTrue(result[0].eligible)

    def test_local_preview_health_only_checks_database(self) -> None:
        with patch.object(main.settings, "redis_enabled", False), patch.object(
            main, "redis_client", None
        ):
            result = main.health(self.db)

        self.assertEqual(result, {"status": "ok", "cache": "disabled"})


if __name__ == "__main__":
    unittest.main()
