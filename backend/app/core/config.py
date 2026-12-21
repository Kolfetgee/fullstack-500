from functools import lru_cache

from pydantic import Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import ArgumentError

SUPPORTED_POSTGRES_DRIVERS: frozenset[str] = frozenset(
    {
        "postgresql",
        "postgresql+psycopg",
    }
)


class ConfigurationError(RuntimeError):
    """Raised when required runtime environment configuration is missing or invalid."""


class AppMetadata(BaseSettings):
    """Non-secret application metadata safe to load without DATABASE_URL (W-03)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    project_name: str = Field(default="Store Simulator")
    project_version: str = Field(default="M5")
    architecture_version: str = Field(default="1.2.2")
    environment: str = Field(default="development")
    cors_origins: str = Field(
        default="http://localhost:15173,http://127.0.0.1:15173"
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


class Settings(AppMetadata):
    """Full runtime settings requiring a valid PostgreSQL DATABASE_URL (W-07)."""

    database_url: str = Field(..., min_length=1)

    @property
    def sqlalchemy_url(self) -> str:
        if self.database_url.startswith("postgresql://"):
            return self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)
        return self.database_url

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("DATABASE_URL must not be empty or whitespace")

        try:
            parsed = make_url(cleaned)
        except ArgumentError as exc:
            raise ValueError("DATABASE_URL is not a valid SQLAlchemy URL") from exc

        if parsed.drivername not in SUPPORTED_POSTGRES_DRIVERS:
            raise ValueError(
                "DATABASE_URL must use a supported PostgreSQL dialect "
                "(postgresql:// or postgresql+psycopg://)"
            )

        if not parsed.host or not parsed.database:
            raise ValueError("DATABASE_URL must specify both host and database name")

        return cleaned


@lru_cache
def get_app_metadata() -> AppMetadata:
    return AppMetadata()


def load_settings(*, env_file: str | None = ".env") -> Settings:
    try:
        return Settings(_env_file=env_file)  # type: ignore[call-arg]
    except ValidationError as exc:
        # Never echo raw environment values (may contain credentials).
        error_fields = sorted(
            {
                ".".join(str(part) for part in err.get("loc", ()))
                for err in exc.errors()
            }
        )
        fields_text = ", ".join(error_fields) or "required settings"
        raise ConfigurationError(
            f"Configuration error: missing or invalid environment settings ({fields_text}). "
            "Set a valid PostgreSQL DATABASE_URL (and POSTGRES_PASSWORD for Docker Compose) "
            "in your local .env file (see .env.example) or process environment."
        ) from None


@lru_cache
def get_settings() -> Settings:
    return load_settings()
