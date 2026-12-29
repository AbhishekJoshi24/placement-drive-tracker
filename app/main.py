import json
from datetime import datetime, time, timedelta, timezone

import jwt
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from jwt import InvalidTokenError
from redis import Redis
from redis.exceptions import RedisError
from rq import Queue, Retry
from rq.exceptions import DuplicateJobError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.chatbot import (
    GeminiNotConfiguredError,
    GeminiServiceError,
    explicit_delete_action,
    generate_gemini_reply,
)
from app.config import settings
from app.database import get_db
from app.eligibility import evaluate_eligibility
from app.models import (
    ApplicationStageEvent,
    CompanyApplication,
    Drive,
    DriveNotification,
    LoginEvent,
    Reminder,
    User,
)
from app.schemas import (
    AdminAnalyticsResponse,
    AdminDriveCreate,
    AdminDriveResponse,
    AdminDriveUpdate,
    AnalyticsResponse,
    CompanyApplicationCreate,
    CompanyApplicationResponse,
    CompanyApplicationUpdate,
    AddApplicationAction,
    ChatActionRequest,
    ChatActionResponse,
    ChatRequest,
    ChatResponse,
    CredentialUpdate,
    DeleteApplicationAction,
    DriveResponse,
    DriveNotificationResponse,
    FunnelStageResponse,
    ListDrivesAction,
    LoginRequest,
    LoginHistoryResponse,
    ProfileUpdate,
    RegisterRequest,
    ReminderResponse,
    TokenResponse,
    UpdateApplicationAction,
    UserResponse,
)
from app.security import ALGORITHM, create_access_token, hash_password, verify_password

app = FastAPI(title="Placement Drive Tracker", version="1.0.0")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
bearer_scheme = HTTPBearer(auto_error=False)
redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
queue_redis_client = Redis.from_url(settings.redis_url)
FUNNEL_STAGES = (
    "Resume submitted",
    "Resume shortlisted",
    "Online assessment",
    "Technical round",
    "HR round",
    "Offer",
)


def is_admin_email(email: str) -> bool:
    allowed_emails = {
        email.strip().lower()
        for email in settings.admin_emails.split(",")
        if email.strip()
    }
    return email.strip().lower() in allowed_emails


def is_admin(user: User) -> bool:
    return is_admin_email(user.email)


def serialize_user(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        batch=user.batch,
        cgpa=user.cgpa,
        created_at=user.created_at,
        role="admin" if is_admin(user) else "student",
    )


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse("app/static/index.html")


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired access token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise credentials_error
    try:
        payload = jwt.decode(
            credentials.credentials, settings.jwt_secret, algorithms=[ALGORITHM]
        )
        subject = payload.get("sub")
        user_id = int(subject)
    except (InvalidTokenError, TypeError, ValueError):
        raise credentials_error from None

    user = db.get(User, user_id)
    if user is None:
        raise credentials_error
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if not is_admin(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Placement administrator access is required.",
        )
    return user


@app.post("/api/auth/register", response_model=TokenResponse, status_code=201)
def register(request: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    existing_user = db.scalar(select(User.id).where(User.email == request.email))
    if existing_user is None and is_admin_email(request.email):
        raise HTTPException(
            status_code=403,
            detail="Create this account before configuring it as a placement administrator.",
        )
    user = User(
        email=request.email,
        full_name=request.full_name,
        batch=request.batch,
        cgpa=request.cgpa,
        password_hash=hash_password(request.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from None
    db.refresh(user)
    return TokenResponse(access_token=create_access_token(user.id))


@app.post("/api/auth/login", response_model=TokenResponse)
def login(request: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(select(User).where(User.email == request.email))
    if user is None or not verify_password(request.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    db.add(LoginEvent(user_id=user.id))
    db.commit()
    return TokenResponse(access_token=create_access_token(user.id))


@app.get("/api/me/login-history", response_model=list[LoginHistoryResponse])
def get_login_history(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[LoginEvent]:
    return db.scalars(
        select(LoginEvent)
        .where(LoginEvent.user_id == user.id)
        .order_by(LoginEvent.logged_in_at.desc(), LoginEvent.id.desc())
        .limit(25)
    ).all()


@app.get("/api/me", response_model=UserResponse)
def get_profile(user: User = Depends(get_current_user)) -> UserResponse:
    return serialize_user(user)


@app.patch("/api/me", response_model=UserResponse)
def update_profile(
    request: ProfileUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> UserResponse:
    updates = request.model_dump(exclude_unset=True)
    if any(value is None for value in updates.values()):
        raise HTTPException(status_code=422, detail="Profile fields must not be null.")
    if "full_name" in updates and not updates["full_name"]:
        raise HTTPException(status_code=422, detail="Name must not be blank.")
    for field, value in updates.items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return serialize_user(user)


@app.patch("/api/me/credentials", response_model=UserResponse)
def update_credentials(
    request: CredentialUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserResponse:
    if not verify_password(request.current_password, user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")

    email_changed = request.email is not None and request.email != user.email
    password_changed = request.new_password is not None
    if not email_changed and not password_changed:
        raise HTTPException(
            status_code=422,
            detail="Enter a new login email or password different from the current one.",
        )

    if email_changed and request.email is not None:
        if is_admin(user) and not is_admin_email(request.email):
            raise HTTPException(
                status_code=409,
                detail="Add the new email to Render's ADMIN_EMAILS before changing this admin login.",
            )
        if not is_admin(user) and is_admin_email(request.email):
            raise HTTPException(
                status_code=409,
                detail="This email is reserved for a placement admin account.",
            )
        existing_user = db.scalar(select(User).where(User.email == request.email))
        if existing_user is not None and existing_user.id != user.id:
            raise HTTPException(
                status_code=409,
                detail="An account with this email already exists.",
            )
        user.email = request.email

    if request.new_password is not None:
        user.password_hash = hash_password(request.new_password)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="An account with this email already exists."
        ) from None
    db.refresh(user)
    return serialize_user(user)


@app.get("/api/applications", response_model=list[CompanyApplicationResponse])
def list_applications(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[CompanyApplication]:
    return db.scalars(
        select(CompanyApplication)
        .where(CompanyApplication.user_id == user.id)
        .order_by(CompanyApplication.updated_at.desc(), CompanyApplication.id.desc())
    ).all()


@app.post(
    "/api/applications",
    response_model=CompanyApplicationResponse,
    status_code=201,
)
def create_application(
    request: CompanyApplicationCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CompanyApplication:
    application = CompanyApplication(
        user_id=user.id,
        company=request.company,
        role=request.role,
        current_stage="Resume submitted",
        expected_ctc_lpa=request.expected_ctc_lpa,
        source_url=str(request.source_url) if request.source_url else None,
        applied_via=request.applied_via,
    )
    db.add(application)
    db.flush()
    db.add(
        ApplicationStageEvent(
            application_id=application.id, stage="Resume submitted"
        )
    )
    db.commit()
    db.refresh(application)
    return application


@app.patch(
    "/api/applications/{application_id}",
    response_model=CompanyApplicationResponse,
)
def update_application(
    application_id: int,
    request: CompanyApplicationUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CompanyApplication:
    application = db.scalar(
        select(CompanyApplication).where(
            CompanyApplication.id == application_id,
            CompanyApplication.user_id == user.id,
        )
    )
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found.")

    updates = request.model_dump(exclude_unset=True)
    if "current_stage" in updates and updates["current_stage"] is None:
        raise HTTPException(status_code=422, detail="Current stage must not be null.")
    stage_changed = (
        "current_stage" in updates
        and updates["current_stage"] != application.current_stage
    )
    for field, value in updates.items():
        setattr(application, field, value)
    if stage_changed:
        db.add(
            ApplicationStageEvent(
                application_id=application.id, stage=updates["current_stage"]
            )
        )
    db.commit()
    db.refresh(application)
    return application


def delete_application(
    application_id: int, user: User, db: Session
) -> str:
    application = db.scalar(
        select(CompanyApplication).where(
            CompanyApplication.id == application_id,
            CompanyApplication.user_id == user.id,
        )
    )
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found.")

    company = application.company
    db.delete(application)
    db.commit()
    return company


@app.post("/api/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatResponse:
    drives = db.scalars(
        select(Drive)
        .where(Drive.active.is_(True))
        .order_by(Drive.deadline, Drive.company)
        .limit(30)
    ).all()
    applications = db.scalars(
        select(CompanyApplication)
        .where(CompanyApplication.user_id == user.id)
        .order_by(CompanyApplication.updated_at.desc())
        .limit(30)
    ).all()
    context = {
        "active_drives": [
            {
                "id": drive.id,
                "company": drive.company,
                "role": drive.role,
                "description": drive.description,
                "deadline": drive.deadline.isoformat(),
                "package_lpa": drive.package_lpa,
            }
            for drive in drives
        ],
        "my_tracker": [
            {
                "application_id": application.id,
                "company": application.company,
                "role": application.role,
                "current_stage": application.current_stage,
                "note": application.note,
            }
            for application in applications
        ],
    }
    delete_action = explicit_delete_action(
        request.messages[-1].content, context["my_tracker"]
    )
    if delete_action is not None:
        result_message = ""
        action = delete_action
    else:
        try:
            result = generate_gemini_reply(request.messages, context)
        except GeminiNotConfiguredError:
            raise HTTPException(
                status_code=503,
                detail="The assistant is not configured. Set GEMINI_API_KEY on the server.",
            ) from None
        except GeminiServiceError:
            raise HTTPException(
                status_code=502, detail="The assistant could not answer right now."
            ) from None
        result_message = result.message
        action = result.action

    if isinstance(action, ListDrivesAction):
        return ChatResponse(
            message=result_message or "Here are the active placement drives.",
            drives=list_drives(user, db),
        )
    if isinstance(action, (UpdateApplicationAction, DeleteApplicationAction)):
        owned_application = db.scalar(
            select(CompanyApplication.id).where(
                CompanyApplication.id == action.application_id,
                CompanyApplication.user_id == user.id,
            )
        )
        if owned_application is None:
            return ChatResponse(
                message="I couldn't find that company in your tracker. Please check its name and try again."
            )
    if isinstance(action, AddApplicationAction):
        message = result_message or f"I can add {action.company} to your tracker."
        return ChatResponse(message=message, pending_action=action)
    if isinstance(action, UpdateApplicationAction):
        message = result_message or "I can update that application in your tracker."
        return ChatResponse(message=message, pending_action=action)
    if isinstance(action, DeleteApplicationAction):
        application = db.get(CompanyApplication, action.application_id)
        message = result_message or (
            f"I can remove {application.company} from your tracker."
            if application is not None
            else "I can remove that application from your tracker."
        )
        return ChatResponse(message=message, pending_action=action)
    return ChatResponse(message=result_message)


@app.post("/api/chat/actions", response_model=ChatActionResponse)
def confirm_chat_action(
    request: ChatActionRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatActionResponse:
    action = request.action
    if isinstance(action, AddApplicationAction):
        application = create_application(
            CompanyApplicationCreate(company=action.company, role=action.role),
            user,
            db,
        )
        message = f"{application.company} was added to your tracker."
        return ChatActionResponse(
            message=message,
            application=CompanyApplicationResponse.model_validate(application),
        )
    if isinstance(action, UpdateApplicationAction):
        updates = {}
        if action.current_stage is not None:
            updates["current_stage"] = action.current_stage
        if action.note is not None:
            updates["note"] = action.note
        application = update_application(
            action.application_id,
            CompanyApplicationUpdate(**updates),
            user,
            db,
        )
        message = f"{application.company}'s tracker update was saved."
        return ChatActionResponse(
            message=message,
            application=CompanyApplicationResponse.model_validate(application),
        )

    company = delete_application(action.application_id, user, db)
    return ChatActionResponse(message=f"{company} was removed from your tracker.")


@app.get("/api/analytics", response_model=AnalyticsResponse)
def get_analytics(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> AnalyticsResponse:
    applications = db.scalars(
        select(CompanyApplication).where(CompanyApplication.user_id == user.id)
    ).all()
    application_ids = {application.id for application in applications}
    stage_ranks = {stage: index for index, stage in enumerate(FUNNEL_STAGES)}
    furthest_reached = {application_id: -1 for application_id in application_ids}
    responded_ids: set[int] = set()
    if application_ids:
        events = db.execute(
            select(ApplicationStageEvent.application_id, ApplicationStageEvent.stage)
            .join(
                CompanyApplication,
                CompanyApplication.id == ApplicationStageEvent.application_id,
            )
            .where(CompanyApplication.user_id == user.id)
        )
        for application_id, stage in events:
            if stage != FUNNEL_STAGES[0]:
                responded_ids.add(application_id)
            if stage in stage_ranks:
                furthest_reached[application_id] = max(
                    furthest_reached[application_id], stage_ranks[stage]
                )

    total = len(applications)
    ctc_values = [
        application.expected_ctc_lpa
        for application in applications
        if application.expected_ctc_lpa is not None
    ]
    funnel = [
        FunnelStageResponse(
            stage=stage,
            reached=sum(rank >= index for rank in furthest_reached.values()),
            conversion_rate=round(
                sum(rank >= index for rank in furthest_reached.values())
                / total
                * 100,
                1,
            )
            if total
            else 0,
        )
        for index, stage in enumerate(FUNNEL_STAGES)
    ]
    return AnalyticsResponse(
        total_applications=total,
        responded_applications=len(responded_ids),
        response_rate=round(len(responded_ids) / total * 100, 1) if total else 0,
        average_ctc_lpa=round(sum(ctc_values) / len(ctc_values), 1)
        if ctc_values
        else None,
        applications_with_ctc=len(ctc_values),
        funnel=funnel,
    )


@app.get(
    "/api/notifications", response_model=list[DriveNotificationResponse]
)
def get_notifications(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[DriveNotificationResponse]:
    records = db.execute(
        select(DriveNotification, Drive)
        .join(Drive, Drive.id == DriveNotification.drive_id)
        .where(DriveNotification.user_id == user.id)
        .order_by(DriveNotification.created_at.desc(), DriveNotification.id.desc())
        .limit(30)
    ).all()
    return [
        DriveNotificationResponse(
            id=notification.id,
            drive_id=drive.id,
            company=drive.company,
            role=drive.role,
            deadline=drive.deadline,
            created_at=notification.created_at,
            read_at=notification.read_at,
        )
        for notification, drive in records
    ]


@app.patch(
    "/api/notifications/{notification_id}/read",
    response_model=DriveNotificationResponse,
)
def mark_notification_read(
    notification_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DriveNotificationResponse:
    notification = db.scalar(
        select(DriveNotification).where(
            DriveNotification.id == notification_id,
            DriveNotification.user_id == user.id,
        )
    )
    if notification is None:
        raise HTTPException(status_code=404, detail="Notification not found.")
    if notification.read_at is None:
        notification.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(notification)
    drive = db.get(Drive, notification.drive_id)
    if drive is None:
        raise HTTPException(status_code=404, detail="Drive not found.")
    return DriveNotificationResponse(
        id=notification.id,
        drive_id=drive.id,
        company=drive.company,
        role=drive.role,
        deadline=drive.deadline,
        created_at=notification.created_at,
        read_at=notification.read_at,
    )


@app.get("/api/admin/analytics", response_model=AdminAnalyticsResponse)
def get_admin_analytics(
    _admin: User = Depends(require_admin), db: Session = Depends(get_db)
) -> AdminAnalyticsResponse:
    students = db.scalars(select(User)).all()
    return AdminAnalyticsResponse(
        student_count=sum(not is_admin(student) for student in students),
        active_drives=db.scalar(
            select(func.count(Drive.id)).where(Drive.active.is_(True))
        )
        or 0,
        total_applications=db.scalar(
            select(func.count(CompanyApplication.id))
        )
        or 0,
    )


@app.get("/api/admin/drives", response_model=list[AdminDriveResponse])
def list_admin_drives(
    _admin: User = Depends(require_admin), db: Session = Depends(get_db)
) -> list[Drive]:
    return db.scalars(
        select(Drive).order_by(Drive.created_at.desc(), Drive.id.desc())
    ).all()


@app.post(
    "/api/admin/drives",
    response_model=AdminDriveResponse,
    status_code=201,
)
def create_admin_drive(
    request: AdminDriveCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Drive:
    now = datetime.now(timezone.utc)
    drive = Drive(
        **request.model_dump(),
        active=True,
        created_by_user_id=admin.id,
        created_at=now,
        updated_at=now,
    )
    db.add(drive)
    db.flush()
    user_ids = db.scalars(select(User.id)).all()
    db.add_all(
        DriveNotification(user_id=user_id, drive_id=drive.id)
        for user_id in user_ids
    )
    db.commit()
    db.refresh(drive)
    return drive


@app.patch(
    "/api/admin/drives/{drive_id}",
    response_model=AdminDriveResponse,
)
def update_admin_drive(
    drive_id: int,
    request: AdminDriveUpdate,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Drive:
    drive = db.get(Drive, drive_id)
    if drive is None:
        raise HTTPException(status_code=404, detail="Drive not found.")
    updates = request.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(drive, field, value)
    drive.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(drive)
    return drive


@app.get("/api/drives", response_model=list[DriveResponse])
def list_drives(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[DriveResponse]:
    if settings.redis_enabled:
        catalog_version = db.scalar(select(func.max(Drive.updated_at)))
        cache_key = f"drives:v2:{catalog_version}:{user.batch}:{user.cgpa.hex()}"
        try:
            cached = redis_client.get(cache_key)
        except RedisError:
            raise HTTPException(status_code=503, detail="Eligibility cache is unavailable.") from None
        if cached:
            return [DriveResponse.model_validate(item) for item in json.loads(cached)]

    drives = db.scalars(
        select(Drive).where(Drive.active.is_(True)).order_by(Drive.deadline, Drive.company)
    ).all()
    results = []
    for drive in drives:
        eligible, note = evaluate_eligibility(
            batch=user.batch,
            cgpa=user.cgpa,
            min_cgpa=drive.min_cgpa,
            eligible_batches=drive.eligible_batches,
        )
        results.append(
            DriveResponse(
                id=drive.id,
                company=drive.company,
                role=drive.role,
                description=drive.description,
                min_cgpa=drive.min_cgpa,
                eligible_batches=drive.eligible_batches,
                deadline=drive.deadline,
                package_lpa=drive.package_lpa,
                eligible=eligible,
                eligibility_note=note,
            )
        )
    if settings.redis_enabled:
        try:
            redis_client.setex(
                cache_key, 60, json.dumps([item.model_dump(mode="json") for item in results])
            )
        except RedisError:
            raise HTTPException(status_code=503, detail="Eligibility cache is unavailable.") from None
    return results


@app.post(
    "/api/drives/{drive_id}/reminders",
    response_model=ReminderResponse,
    status_code=202,
)
def create_reminder(
    drive_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReminderResponse:
    drive = db.get(Drive, drive_id)
    if drive is None or not drive.active:
        raise HTTPException(status_code=404, detail="Drive not found.")
    if not settings.redis_enabled or not settings.smtp_host:
        raise HTTPException(status_code=503, detail="Email reminders are not configured.")
    reminder = db.scalar(
        select(Reminder).where(
            Reminder.user_id == user.id, Reminder.drive_id == drive.id
        )
    )

    job_id = f"reminder-{user.id}-{drive.id}"
    confirmation_job_id = f"reminder-confirmation-{user.id}-{drive.id}"
    queue = Queue("reminders", connection=queue_redis_client)

    if reminder is not None:
        if reminder.confirmation_job_id:
            return ReminderResponse(
                job_id=reminder.job_id,
                confirmation_job_id=reminder.confirmation_job_id,
                scheduled_for=reminder.scheduled_for,
                already_scheduled=True,
                confirmation_queued=False,
            )

        confirmation_pipeline = queue_redis_client.pipeline()
        try:
            queue.enqueue(
                "app.reminders.send_confirmation",
                user.email,
                user.full_name,
                drive.company,
                drive.role,
                drive.deadline.isoformat(),
                reminder.scheduled_for.isoformat(),
                job_id=confirmation_job_id,
                retry=Retry(max=3, interval=[60, 300, 900]),
                pipeline=confirmation_pipeline,
            )
            confirmation_pipeline.execute()
        except DuplicateJobError:
            raise HTTPException(status_code=409, detail="Confirmation email is already queued.") from None
        except RedisError:
            raise HTTPException(status_code=503, detail="Reminder queue is unavailable.") from None

        reminder.confirmation_job_id = confirmation_job_id
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(status_code=409, detail="A reminder is already scheduled.") from None
        return ReminderResponse(
            job_id=reminder.job_id,
            confirmation_job_id=confirmation_job_id,
            scheduled_for=reminder.scheduled_for,
            already_scheduled=True,
            confirmation_queued=True,
        )

    scheduled_for = datetime.combine(
        drive.deadline - timedelta(days=1), time(hour=9), tzinfo=timezone.utc
    )
    if scheduled_for <= datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="This drive's reminder time has passed.")

    reminder = Reminder(
        user_id=user.id,
        drive_id=drive.id,
        job_id=job_id,
        confirmation_job_id=confirmation_job_id,
        scheduled_for=scheduled_for,
    )
    db.add(reminder)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A reminder is already scheduled.") from None

    queue_pipeline = queue_redis_client.pipeline()
    try:
        queue.enqueue(
            "app.reminders.send_confirmation",
            user.email,
            user.full_name,
            drive.company,
            drive.role,
            drive.deadline.isoformat(),
            scheduled_for.isoformat(),
            job_id=confirmation_job_id,
            retry=Retry(max=3, interval=[60, 300, 900]),
            pipeline=queue_pipeline,
        )
        queue.enqueue_at(
            scheduled_for,
            "app.reminders.send_reminder",
            user.email,
            user.full_name,
            drive.company,
            drive.role,
            drive.deadline.isoformat(),
            job_id=job_id,
            retry=Retry(max=3, interval=[60, 300, 900]),
            pipeline=queue_pipeline,
        )
        queue_pipeline.execute()
    except DuplicateJobError:
        db.delete(reminder)
        db.commit()
        raise HTTPException(status_code=409, detail="A reminder is already scheduled.") from None
    except RedisError:
        db.delete(reminder)
        db.commit()
        raise HTTPException(status_code=503, detail="Reminder queue is unavailable.") from None

    return ReminderResponse(
        job_id=job_id,
        confirmation_job_id=confirmation_job_id,
        scheduled_for=scheduled_for,
        already_scheduled=False,
        confirmation_queued=True,
    )


@app.get("/api/health")
def health(db: Session = Depends(get_db)) -> dict[str, str]:
    db.execute(select(1))
    if not settings.redis_enabled:
        return {"status": "ok", "cache": "disabled"}
    try:
        redis_client.ping()
    except RedisError:
        raise HTTPException(status_code=503, detail="Redis is unavailable.") from None
    return {"status": "ok", "cache": "connected"}
