import secrets

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./placement.db"
    redis_url: str = "redis://localhost:6379/0"
    redis_enabled: bool = True
    jwt_secret: str = Field(default_factory=lambda: secrets.token_urlsafe(32))
    access_token_minutes: int = 60
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_starttls: bool = True
    smtp_username: str = ""
    smtp_password: str = ""
    mail_from: str = "Placement Drive Tracker <noreply@example.com>"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
