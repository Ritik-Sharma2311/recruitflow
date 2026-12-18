"""
App-wide settings, loaded from environment variables (.env in dev).
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # App
    PROJECT_NAME: str = "RecruitFlow"
    ENV: str = "development"

    # DB
    DATABASE_URL: str = "postgresql+psycopg://recruitflow:recruitflow@localhost:5432/recruitflow"

    # Auth
    SECRET_KEY: str = "change-me-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 1 day

    # Anti-malicious-login protection
    MAX_FAILED_LOGIN_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15

    # Uploads
    CV_UPLOAD_DIR: str = "uploads/cvs"
    MAX_CV_SIZE_MB: int = 5

    # Virus scanning (ClamAV via clamd). Mandatory: every CV upload is
    # scanned and uploads are rejected if clamd can't be reached. See the
    # `clamav` service in docker-compose.yml.
    CLAMD_HOST: str = "clamav"
    CLAMD_PORT: int = 3310
    CLAMD_TIMEOUT_SECONDS: float = 30


settings = Settings()
