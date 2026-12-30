from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Dict, Optional
from pydantic import Field


class Settings(BaseSettings):
    PROJECT_NAME: str = "Automated Timetable Scheduler"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"

    DATABASE_URL: str = "sqlite+aiosqlite:///:memory:"
    SYNC_DATABASE_URL: str = "sqlite:///:memory:"
    # Optional dedicated least-privilege platform-admin DB URL whose login role
    # is a member of `timetable_platform_admin` (NEVER `timetable_app`). Used
    # exclusively by SUPER_ADMIN institution provisioning and lifecycle routes.
    PLATFORM_ADMIN_DATABASE_URL: Optional[str] = None
    METADATA_DATABASE_URL: Optional[str] = None
    DB_POOL_SIZE: int = 20
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800

    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    SECRET_KEY: str = Field(min_length=32)
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    # Callback tokens for durable substitute offers use a dedicated rotatable
    # keyring. No fallback to JWT/WAHA keys is allowed; delivery is disabled
    # when these are not configured.
    SUBSTITUTE_OFFER_HMAC_ACTIVE_KEY_ID: Optional[str] = None
    SUBSTITUTE_OFFER_HMAC_KEYS: Dict[str, str] = Field(default_factory=dict)
    SUBSTITUTE_OFFER_TTL_SECONDS: int = Field(default=900, ge=60, le=604800)

    # Phase 0 Authentication & Bootstrap Credentials (Argon2id)
    # Strict Fail-Closed Security: No default credentials or usable fallback
    # hashes are hardcoded in the codebase. Administrators must provide credentials
    # via environment variables (.env) generated with generate_bootstrap_credentials.py.
    BOOTSTRAP_SUPER_ADMIN_EMAIL: Optional[str] = None
    BOOTSTRAP_SUPER_ADMIN_PASSWORD_HASH: Optional[str] = None
    BOOTSTRAP_ADMIN_EMAIL: Optional[str] = None
    BOOTSTRAP_ADMIN_PASSWORD_HASH: Optional[str] = None
    BOOTSTRAP_COORDINATOR_EMAIL: Optional[str] = None
    BOOTSTRAP_COORDINATOR_PASSWORD_HASH: Optional[str] = None
    BOOTSTRAP_HOD_EMAIL: Optional[str] = None
    BOOTSTRAP_HOD_PASSWORD_HASH: Optional[str] = None
    MAX_UPLOAD_SIZE_BYTES: int = 15 * 1024 * 1024  # 15 MB Max Payload Capping
    MAX_XLSX_ZIP_ENTRIES: int = Field(default=200, ge=10, le=5000)
    MAX_XLSX_MEMBER_BYTES: int = Field(default=50 * 1024 * 1024, ge=1024 * 1024)
    MAX_XLSX_UNCOMPRESSED_BYTES: int = Field(default=100 * 1024 * 1024, ge=5 * 1024 * 1024)
    MAX_XLSX_COMPRESSION_RATIO: float = Field(default=100.0, ge=5.0, le=1000.0)
    # Comma-separated explicit Host header allowlist (e.g. "timetable.example.edu,localhost").
    # Empty or "*" disables TrustedHostMiddleware for local/test environments.
    TRUSTED_HOSTS: str = "*"

    # Google Gemini System 2 LLM Integration
    GEMINI_API_KEY: Optional[str] = None
    GEMINI_MODEL: str = "gemini-3.5-flash"

    # Production CORS Whitelist
    ALLOWED_ORIGINS: list[str] = [
        "http://localhost",
        "http://127.0.0.1",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]
    # Hosts accepted by the SDK's DNS-rebinding guard. Deployments behind a
    # public domain must set this to their exact service hostnames.
    MCP_ALLOWED_HOSTS: str = "localhost,localhost:8000,127.0.0.1,127.0.0.1:8000"

    # A blank environment variable must not override a typed default. In
    # particular, Pydantic Settings otherwise tries json.loads("") for the
    # ALLOWED_ORIGINS list and prevents the API from starting.
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
    )

    def model_post_init(self, __context) -> None:
        import os as _os
        if any(str(o).strip() == "*" for o in (self.ALLOWED_ORIGINS or [])):
            raise ValueError(
                "Wildcard '*' is forbidden in ALLOWED_ORIGINS when allow_credentials=True."
            )
        env_name = _os.getenv("ENVIRONMENT") or _os.getenv("APP_ENV") or ""
        if env_name.strip().lower() == "production":
            localhost_origins = [
                o for o in (self.ALLOWED_ORIGINS or [])
                if "localhost" in str(o).lower() or "127.0.0.1" in str(o)
            ]
            if localhost_origins:
                raise ValueError(
                    f"Loopback origins are forbidden in production ALLOWED_ORIGINS: {localhost_origins}"
                )


settings = Settings()

