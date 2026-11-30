import pytest
from pydantic import ValidationError

from app.config import Settings


def _production_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_env": "production",
        "database_url": "postgresql+psycopg://user:password@host.docker.internal:5432/cargonex",
        "frontend_origin": "https://tms.example.com",
        "jwt_secret": "a-unique-secret-value-with-more-than-32-characters",
        "docs_enabled": False,
        "storage_backend": "local",
    }
    values.update(overrides)
    return Settings.model_validate(values)


def test_production_configuration_accepts_postgres_and_secure_origin() -> None:
    settings = _production_settings()

    assert settings.app_env == "production"
    assert settings.database_url.startswith("postgresql+psycopg://")


@pytest.mark.parametrize(
    "overrides",
    [
        {"app_env": "prod"},
        {"database_url": "sqlite:////tmp/cargonex.db"},
        {"frontend_origin": "http://tms.example.com"},
        {"docs_enabled": True},
        {"jwt_secret": "too-short"},
        {"jwt_secret": "REPLACE_WITH_OUTPUT_OF_openssl_rand_base64_48"},
        {"storage_backend": "unknown"},
        {"storage_backend": "s3", "s3_bucket": ""},
    ],
)
def test_production_configuration_rejects_unsafe_or_incomplete_settings(
    overrides: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        _production_settings(**overrides)