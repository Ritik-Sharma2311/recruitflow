"""
App-wide settings, loaded from environment variables (.env in dev).
"""
from datetime import datetime

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Values that appear in this repository, so anyone can read them.
PUBLIC_SECRET_KEYS = {"change-me-in-production", "replace-with-a-long-random-string"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", validate_default=True)

    # App
    PROJECT_NAME: str = "RecruitFlow"
    # Comma-separated addresses the frontend is served from (browser CORS).
    CORS_ORIGINS: str = "http://localhost:5173"
    ENV: str = "development"

    # DB
    DATABASE_URL: str = "postgresql+psycopg://recruitflow:recruitflow@localhost:5432/recruitflow"

    # Auth
    SECRET_KEY: str = "change-me-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 1 day

    @field_validator("SECRET_KEY")
    @classmethod
    def strong_secret_key(cls, value: str) -> str:
        if value in PUBLIC_SECRET_KEYS or len(value) < 32:
            raise ValueError(
                "SECRET_KEY must be a private random value of at least 32 characters. Generate one with: "
                'python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
        return value

    @field_validator("INBOX_START_DATE")
    @classmethod
    def valid_start_date(cls, value: str) -> str:
        if value:
            datetime.strptime(value, "%Y-%m-%d")  # raises with a readable message
        return value

    # When set, creating a recruiter account needs this code. Empty = open signup.
    SIGNUP_CODE: str = ""

    # Anti-malicious-login protection
    MAX_FAILED_LOGIN_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15

    # Uploads
    CV_UPLOAD_DIR: str = "uploads/cvs"
    MAX_CV_SIZE_MB: int = 5

    # How uploaded CVs are stored and virus-scanned. Every CV is scanned and
    # nothing is served until its scan says clean (unknown = blocked).
    #   "s3":     CVs go to a private S3 bucket and AWS GuardDuty Malware
    #             Protection scans each object (asynchronously, so a new CV
    #             is "pending" for a few seconds). Needs no scanner on this
    #             server. See S3_BUCKET below.
    #   "api":    CVs go to local disk after a hosted scanning API (Cloudmersive)
    #             says they are clean. Nothing heavy to run; needs an API key.
    #   "clamav": CVs go to local disk and are scanned synchronously by a
    #             clamd daemon (docker compose --profile clamav up -d).
    CV_SCAN_MODE: str = "s3"

    # s3 mode. Leave the AWS keys empty to use the default AWS credential
    # chain (an IAM role on EC2/ECS/Lambda); set them for local development.
    S3_BUCKET: str = ""
    S3_CV_PREFIX: str = "cvs/"
    AWS_REGION: str = ""
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    # A CV still unscanned after this long is treated as failed (the usual
    # cause is GuardDuty Malware Protection not enabled on the bucket).
    CV_SCAN_TIMEOUT_MINUTES: int = 15
    # After an upload, the server checks for the scan result in the
    # background for this long, every CV_SCAN_POLL_INTERVAL_SECONDS.
    CV_SCAN_POLL_SECONDS: float = 90
    CV_SCAN_POLL_INTERVAL_SECONDS: float = 3

    # api mode: a hosted virus-scanning API. The key is sent in an "Apikey"
    # header; the file goes to the provider over HTTPS and is refused unless the
    # reply says it is clean. Free keys allow one request at a time.
    CLOUD_SCAN_API_KEY: str = ""
    CLOUD_SCAN_URL: str = "https://api.cloudmersive.com/virus/scan/file"
    CLOUD_SCAN_TIMEOUT_SECONDS: float = 30

    # clamav mode: the clamd daemon. Uploads are rejected if it is unreachable.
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
    # Extra OAuth scopes requested when a recruiter connects LinkedIn, space
    # separated. Reading comments on a post needs r_member_social_feed, which
    # LinkedIn only grants to select developers: add it here ONLY once LinkedIn
    # has approved it for your app, or the Connect flow will be refused.
    LINKEDIN_EXTRA_SCOPES: str = ""
    # Public URL of the frontend, used for the "Apply here" link in posts.
    PUBLIC_APP_URL: str = "http://localhost:5173"

    # Hiring mailbox (Gmail). Applicants who email their CV to this address
    # show up in the recruiter's inbox. Use a Gmail "app password" (Google
    # account > Security > 2-Step Verification > App passwords), never the
    # normal password. Leave empty to turn the mailbox off.
    GMAIL_ADDRESS: str = ""
    GMAIL_APP_PASSWORD: str = ""
    IMAP_HOST: str = "imap.gmail.com"
    SMTP_HOST: str = "smtp.gmail.com"
    # Which recruiter owns mail that arrives. If empty and there is exactly one
    # recruiter, that recruiter is used.
    INBOX_RECRUITER_EMAIL: str = ""
    # How often the server checks the mailbox; 0 = only when "Sync" is clicked.
    INBOX_POLL_SECONDS: int = 60
    # Ignore mail received before this date (YYYY-MM-DD). Empty = all unread mail.
    INBOX_START_DATE: str = ""
    # Email the recruiter when a new applicant arrives.
    NOTIFY_ON_NEW_APPLICATION: bool = True

    # Public apply form: applications allowed per IP address.
    PUBLIC_APPLY_RATE_LIMIT: str = "30/hour"


settings = Settings()
