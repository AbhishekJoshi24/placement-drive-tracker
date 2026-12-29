from datetime import date, datetime
from typing import Annotated, Literal, Union

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)


ApplicationStage = Literal[
    "Resume submitted",
    "Resume shortlisted",
    "Online assessment",
    "Technical round",
    "HR round",
    "Offer",
    "Rejected",
]


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=100)
    batch: int = Field(ge=2000, le=2100)
    cgpa: float = Field(ge=0, le=10)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).lower()

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Name must not be blank.")
        return normalized


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).lower()


class ProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    batch: int | None = Field(default=None, ge=2000, le=2100)
    cgpa: float | None = Field(default=None, ge=0, le=10)

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Name must not be blank.")
        return normalized


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    id: int
    email: EmailStr
    full_name: str
    batch: int
    cgpa: float
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DriveResponse(BaseModel):
    id: int
    company: str
    role: str
    description: str
    min_cgpa: float
    eligible_batches: list[int]
    deadline: date
    package_lpa: float | None
    eligible: bool
    eligibility_note: str | None


class ReminderResponse(BaseModel):
    job_id: str
    confirmation_job_id: str
    scheduled_for: datetime
    already_scheduled: bool
    confirmation_queued: bool


class CompanyApplicationCreate(BaseModel):
    company: str = Field(min_length=1, max_length=120)
    role: str | None = Field(default=None, max_length=160)

    @field_validator("company")
    @classmethod
    def normalize_company(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Company name must not be blank.")
        return normalized

    @field_validator("role")
    @classmethod
    def normalize_role(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class CompanyApplicationUpdate(BaseModel):
    current_stage: ApplicationStage | None = None
    note: str | None = Field(default=None, max_length=240)

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class CompanyApplicationResponse(BaseModel):
    id: int
    company: str
    role: str | None
    current_stage: ApplicationStage
    note: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LoginHistoryResponse(BaseModel):
    id: int
    logged_in_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1200)

    @field_validator("content")
    @classmethod
    def normalize_content(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Chat message must not be blank.")
        return normalized


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def end_with_user_message(self) -> "ChatRequest":
        if self.messages[-1].role != "user":
            raise ValueError("The latest chat message must be from the user.")
        return self


class ListDrivesAction(BaseModel):
    type: Literal["list_drives"]


class AddApplicationAction(BaseModel):
    type: Literal["add_application"]
    company: str = Field(min_length=1, max_length=120)
    role: str | None = Field(default=None, max_length=160)

    @field_validator("company")
    @classmethod
    def normalize_company(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Company name must not be blank.")
        return normalized

    @field_validator("role")
    @classmethod
    def normalize_role(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class UpdateApplicationAction(BaseModel):
    type: Literal["update_application"]
    application_id: int = Field(ge=1)
    current_stage: ApplicationStage | None = None
    note: str | None = Field(default=None, max_length=240)

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @model_validator(mode="after")
    def require_an_update(self) -> "UpdateApplicationAction":
        if self.current_stage is None and self.note is None:
            raise ValueError("A stage or note update is required.")
        return self


class DeleteApplicationAction(BaseModel):
    type: Literal["delete_application"]
    application_id: int = Field(ge=1)


ChatAction = Annotated[
    Union[
        ListDrivesAction,
        AddApplicationAction,
        UpdateApplicationAction,
        DeleteApplicationAction,
    ],
    Field(discriminator="type"),
]
ChatTrackerAction = Annotated[
    Union[AddApplicationAction, UpdateApplicationAction, DeleteApplicationAction],
    Field(discriminator="type"),
]


class ChatResponse(BaseModel):
    message: str = Field(max_length=1200)
    pending_action: ChatTrackerAction | None = None
    drives: list[DriveResponse] = Field(default_factory=list)


class ChatActionRequest(BaseModel):
    action: ChatTrackerAction


class ChatActionResponse(BaseModel):
    message: str
    application: CompanyApplicationResponse | None = None
