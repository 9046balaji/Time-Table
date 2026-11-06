from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional


class Settings(BaseSettings):
    PROJECT_NAME: str = "VFSTR ACSE Automated Timetable Scheduler"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"

    DATABASE_URL: str = "postgresql+asyncpg://vfstr:password@localhost:5432/timetable_db"
    SYNC_DATABASE_URL: str = "postgresql://vfstr:password@localhost:5432/timetable_db"
    DB_POOL_SIZE: int = 20
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800

    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    SECRET_KEY: str = "09d25e094faa6ca2556c818166b7a9563b93f7099f6f0f4caa6cf63b88e8d3e7"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    # Phase 0 Authentication & Bootstrap Credentials (Argon2id)
    # Strict Fail-Closed Security: No default credentials or usable fallback
    # hashes are hardcoded in the codebase. Administrators must provide credentials
    # via environment variables (.env) generated with generate_bootstrap_credentials.py.
    BOOTSTRAP_ADMIN_EMAIL: Optional[str] = None
    BOOTSTRAP_ADMIN_PASSWORD_HASH: Optional[str] = None
    BOOTSTRAP_COORDINATOR_EMAIL: Optional[str] = None
    BOOTSTRAP_COORDINATOR_PASSWORD_HASH: Optional[str] = None
    BOOTSTRAP_HOD_EMAIL: Optional[str] = None
    BOOTSTRAP_HOD_PASSWORD_HASH: Optional[str] = None
    DEMO_LOGIN_USERNAME: Optional[str] = None
    DEMO_LOGIN_PASSWORD_HASH: Optional[str] = None

    SOLVER_DEFAULT_TIMEOUT: int = 120
    SOLVER_MAX_WORKERS: int = 8
    MAX_UPLOAD_SIZE_BYTES: int = 15 * 1024 * 1024  # 15 MB Max Payload Capping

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
        "https://timetable.vignan.ac.in",
    ]

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()

