from pathlib import Path

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_JWT_SECRET = "dev-only-jwt-secret-never-use-outside-development"  # noqa: S105

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SQLITE_URL = f"sqlite:///{BACKEND_DIR / 'cargonex.db'}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    app_env: str = "development"
    # Local default needs no database server. The absolute path keeps SQLite stable whether
    # Uvicorn is started from backend/, the workspace root, or another directory.
    database_url: str = DEFAULT_SQLITE_URL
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
        if self.app_env not in {"development", "demo", "production"}:
            raise ValueError("APP_ENV must be development, demo, or production.")
        if self.app_env != "development" and (
            self.jwt_secret == DEV_JWT_SECRET
            or self.jwt_secret.startswith("REPLACE_")
            or len(self.jwt_secret) < 32
        ):
            raise ValueError("Set JWT_SECRET to 32+ random characters outside development.")
        if self.storage_backend not in {"local", "s3"}:
            raise ValueError("STORAGE_BACKEND must be either 'local' or 's3'.")
        if self.storage_backend == "s3" and not self.s3_bucket.strip():
            raise ValueError("Set S3_BUCKET when STORAGE_BACKEND=s3.")
        if self.app_env == "production":
            if not self.database_url.startswith("postgresql+psycopg://"):
                raise ValueError("Production requires a PostgreSQL DATABASE_URL.")
            if not self.frontend_origin.startswith("https://"):
                raise ValueError("Production FRONTEND_ORIGIN must use HTTPS.")
            if self.docs_enabled:
                raise ValueError("API docs must be disabled in production.")
        return self


settings = Settings()
