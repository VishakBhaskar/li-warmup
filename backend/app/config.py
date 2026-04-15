from pathlib import Path

from pydantic_settings import BaseSettings

BACKEND_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5433/linkedin_warmup"
    WORKER_SECRET_TOKEN: str = "dev-secret-token"
    FRONTEND_URL: str = "http://localhost:5173"
    SECRET_KEY: str = "change-me-in-production"
    RESEND_API_KEY: str = ""
    ALERT_EMAIL: str = ""
    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""
    DEBUG_ARTIFACTS_DIR: str = str(BACKEND_ROOT / "debug_artifacts")
    DEBUG_ARTIFACT_MAX_PER_JOB: int = 4
    DEBUG_ARTIFACT_MAX_BYTES: int = 524288

    model_config = {"env_file": ".env"}


settings = Settings()
