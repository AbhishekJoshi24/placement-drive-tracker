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
from sqlalchemy import select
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
from app.models import CompanyApplication, Drive, LoginEvent, Reminder, User
from app.schemas import (
    CompanyApplicationCreate,
    CompanyApplicationResponse,
    CompanyApplicationUpdate,
    AddApplicationAction,
    ChatActionRequest,
    ChatActionResponse,
    ChatRequest,
    ChatResponse,
    DeleteApplicationAction,
    DriveResponse,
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


@app.post("/api/auth/register", response_model=TokenResponse, status_code=201)
def register(request: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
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
def get_profile(user: User = Depends(get_current_user)) -> User:
    return user


@app.patch("/api/me", response_model=UserResponse)
def update_profile(
    request: ProfileUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> User:
    updates = request.model_dump(exclude_unset=True)
    if any(value is None for value in updates.values()):
        raise HTTPException(status_code=422, detail="Profile fields must not be null.")
    if "full_name" in updates and not updates["full_name"]:
        raise HTTPException(status_code=422, detail="Name must not be blank.")
    for field, value in updates.items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user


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
    )
    db.add(application)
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
    for field, value in updates.items():
        setattr(application, field, value)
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


@app.get("/api/drives", response_model=list[DriveResponse])
def list_drives(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[DriveResponse]:
    cache_key = f"drives:v1:{user.batch}:{user.cgpa.hex()}"
    if settings.redis_enabled:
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
