from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_JWT_SECRET = "dev-only-jwt-secret-never-use-outside-development"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    app_env: str = "development"
    # Local default needs no database server. Production sets a PostgreSQL URL (db-setup.sql).
    database_url: str = "sqlite:///./cargonex.db"
    frontend_origin: str = "http://localhost:5173"
    docs_enabled: bool = False

    jwt_secret: str = DEV_JWT_SECRET
    access_token_minutes: int = 15
    refresh_token_hours: int = 8
    cookie_domain: str | None = None

    storage_backend: str = "local"  # local | s3
    storage_dir: str = "storage"  # local backend only, relative to backend/
    s3_bucket: str = ""
    aws_region: str = "me-central-1"  # UAE
    smtp_host: str = ""  # blank = log emails instead of sending
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = ""
    google_maps_api_key: str = ""
    # Stripe (subscriptions). Blank = online payment is off; the pay buttons say so.
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, v: str) -> str:
        if v.startswith("postgresql://"):
            return v.replace("postgresql://", "postgresql+psycopg://", 1)
        if v.startswith("postgres://"):
            return v.replace("postgres://", "postgresql+psycopg://", 1)
        return v

    @model_validator(mode="after")
    def real_secret_outside_dev(self) -> "Settings":
        if self.app_env != "development" and (
            self.jwt_secret == DEV_JWT_SECRET or len(self.jwt_secret) < 32
        ):
            raise ValueError("Set JWT_SECRET to 32+ random characters outside development.")
        return self


settings = Settings()
