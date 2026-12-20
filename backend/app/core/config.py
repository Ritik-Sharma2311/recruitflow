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

    # Automatic LinkedIn posting for new jobs (see app/services/linkedin.py).
    # "mock" simulates LinkedIn (default, safe for dev/demo), "api" posts for
    # real, "off" disables it.
    LINKEDIN_MODE: str = "mock"
    LINKEDIN_ACCESS_TOKEN: str = ""
    # Who the post is published as in "api" mode:
    # "organization": the company page (needs LINKEDIN_ORGANIZATION_ID and
    #   LinkedIn's approval for the w_organization_social scope).
    # "person": the profile that owns the token (w_member_social, which
    #   LinkedIn grants instantly; the profile ID is looked up automatically).
    LINKEDIN_AUTHOR_TYPE: str = "organization"
    LINKEDIN_ORGANIZATION_ID: str = ""
    # "Connect LinkedIn" (OAuth): the LinkedIn developer app's credentials.
    # Set once by whoever runs RecruitFlow; each recruiter then connects their
    # own LinkedIn account from the dashboard and posts go to their profile.
    LINKEDIN_CLIENT_ID: str = ""
    LINKEDIN_CLIENT_SECRET: str = ""
    LINKEDIN_REDIRECT_URI: str = "http://localhost:8000/api/linkedin/callback"
    # Visibility of "person" posts: CONNECTIONS (only your connections) or
    # PUBLIC. Company-page posts are always PUBLIC.
    LINKEDIN_VISIBILITY: str = "CONNECTIONS"
    # LinkedIn API version (YYYYMM). Empty = pick one automatically from
    # today's date; LinkedIn retires each version after about a year.
    LINKEDIN_API_VERSION: str = ""
    LINKEDIN_MOCK_DELAY_SECONDS: float = 1.5
    # Public URL of the frontend, used for the "Apply here" link in posts.
    PUBLIC_APP_URL: str = "http://localhost:5173"


settings = Settings()
