from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

_PLACEHOLDER_SECRETS = {
    "change-me",
    "change-me-to-a-long-random-secret",
    "replace-with-a-long-random-jwt-secret-value",
    "test-jwt-secret-not-for-production",
}
_PLACEHOLDER_PASSWORDS = {
    "change-me",
    "postgres",
    "password",
    "replace-with-a-long-random-database-password",
}


def normalize_database_url(url: str) -> str:
    """Accept Render/libpq URLs and the SQLAlchemy psycopg3 driver name."""
    normalized = url.strip()
    if normalized.startswith("postgres://"):
        normalized = "postgresql://" + normalized[len("postgres://") :]
    if normalized.startswith("postgresql://") and "+psycopg" not in normalized.split("://", 1)[0]:
        normalized = "postgresql+psycopg://" + normalized[len("postgresql://") :]
    host = normalized.split("@")[-1].lower()
    if "sslmode=" not in normalized and (
        "render.com" in host or host.startswith("dpg-") or ".dpg-" in host
    ):
        separator = "&" if "?" in normalized else "?"
        normalized = f"{normalized}{separator}sslmode=require"
    return normalized


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Madweb CRM"
    app_env: str = "development"
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    postgres_user: str | None = None
    postgres_password: str | None = None
    postgres_db: str | None = None
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    database_url: str | None = Field(default=None)

    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 720
    shop_timezone: str = "Asia/Kolkata"

    db_connect_retries: int = 10
    db_connect_retry_delay_seconds: float = 1.0

    aws_region: str | None = None
    s3_backup_bucket: str | None = None
    backup_metadata_dir: str = "/var/lib/crm-backup/metadata"
    backup_status_token: str | None = None
    backup_schedule: str = "0 2 * * *"
    backup_retention_days: int = 30
    backup_download_ttl_seconds: int = 120

    @model_validator(mode="after")
    def require_database_configuration(self) -> "Settings":
        has_url = bool(self.database_url)
        has_parts = all(
            [self.postgres_user, self.postgres_password, self.postgres_db]
        )
        if not has_url and not has_parts:
            raise ValueError(
                "Set DATABASE_URL or POSTGRES_USER, POSTGRES_PASSWORD, and POSTGRES_DB."
            )
        try:
            ZoneInfo(self.shop_timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(
                f"SHOP_TIMEZONE is not a valid IANA timezone: {self.shop_timezone}"
            ) from exc
        if self.app_env == "production":
            if self.jwt_secret.strip() in _PLACEHOLDER_SECRETS:
                raise ValueError(
                    "JWT_SECRET must be a unique production secret, not a placeholder."
                )
            if (
                self.postgres_password
                and self.postgres_password.strip() in _PLACEHOLDER_PASSWORDS
            ):
                raise ValueError(
                    "POSTGRES_PASSWORD must not be a placeholder in production."
                )
        return self

    @property
    def sqlalchemy_database_uri(self) -> str:
        if self.database_url:
            return normalize_database_url(self.database_url)
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        ).render_as_string(hide_password=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()
