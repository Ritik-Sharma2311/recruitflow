"""
Automatic LinkedIn posting for new jobs.

When a recruiter creates a job, a post is built from a LinkedIn-style job
template and published in the background, so nobody has to copy the job to
LinkedIn by hand.

Two publishers, chosen by LINKEDIN_MODE:
- "mock" (default): simulates LinkedIn. Nothing leaves the server; the post
  gets a fake ID. Used for local development and demos.
- "api": publishes a real post through LinkedIn's Posts API, as either
  - the company page (LINKEDIN_AUTHOR_TYPE=organization): needs a developer
    app approved for organization posting, a token with the
    w_organization_social scope and the organization's numeric ID; or
  - a personal profile (LINKEDIN_AUTHOR_TYPE=person): needs a token with the
    openid, profile and w_member_social scopes, which LinkedIn grants without
    review. The profile ID is read from the token via the userinfo endpoint.
  Note: this creates a feed post announcing the job. Native listings in
  LinkedIn's Jobs tab use a separate Job Posting API that LinkedIn only opens
  to approved partners.
- "off": no LinkedIn posts are created.

Recruiters can also connect their own LinkedIn account ("Connect LinkedIn",
see app/api/linkedin_oauth.py). When the job's recruiter is connected, the
post is published to their profile with their token, whatever the mode
(except "off"); post.mode is then "profile".
"""
from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

from app.core.config import settings
from app.core.crypto import decrypt
from app.db.session import SessionLocal
from app.models.job import Job, JobTemplate
from app.models.linkedin import LinkedInConnection, LinkedInPost, LinkedInPostStatus

logger = logging.getLogger("linkedin")

LINKEDIN_POSTS_URL = "https://api.linkedin.com/rest/posts"
LINKEDIN_USERINFO_URL = "https://api.linkedin.com/v2/userinfo"
PERSON_VISIBILITIES = ("CONNECTIONS", "PUBLIC")
# How many older monthly versions to try if LinkedIn says one isn't active.
VERSION_FALLBACKS = 3


def _months_back(yyyymm: str, months: int) -> str:
    year, month = int(yyyymm[:4]), int(yyyymm[4:6])
    index = year * 12 + (month - 1) - months
    return f"{index // 12:04d}{index % 12 + 1:02d}"


def default_api_version(today: datetime | None = None) -> str:
    """A recent LinkedIn API version: two months back, so it's surely released."""
    today = today or datetime.now(timezone.utc)
    return _months_back(f"{today.year:04d}{today.month:02d}", 2)
MAX_DESCRIPTION_CHARS = 1200


def http_client() -> httpx.Client:
    """All LinkedIn HTTP calls go through here (tests swap in a fake transport)."""
    return httpx.Client(timeout=15)


class LinkedInPublishError(Exception):
    """Publishing failed; the message is shown to the recruiter."""


@dataclass
class PublishResult:
    external_id: str
    post_url: str | None


# ---------------------------------------------------------------- template


def _hashtag(text: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", text)
    return "#" + "".join(w[:1].upper() + w[1:] for w in words) if words else ""


def build_post_text(job: Job, company_name: str | None, template: JobTemplate | None = None) -> str:
    """Render the job as a LinkedIn post, following a typical job-post layout."""
    company = company_name or "our team"
    details = " · ".join(part for part in [job.location, job.employment_type] if part)

    description = job.description.strip()
    if len(description) > MAX_DESCRIPTION_CHARS:
        description = description[:MAX_DESCRIPTION_CHARS].rstrip() + "…"

    lines = [f"🚀 We're hiring at {company}: {job.title}"]
    if details:
        lines.append(f"📍 {details}")
    lines += ["", description]

    # Extra structured fields from a LinkedIn-style job template, if used.
    fields = (template.fields if template else None) or {}
    skills = fields.get("skills")
    if isinstance(skills, list) and skills:
        lines += ["", "🛠 Skills: " + ", ".join(str(s) for s in skills)]
    if fields.get("seniority"):
        lines.append(f"🎯 Level: {fields['seniority']}")

    apply_url = f"{settings.PUBLIC_APP_URL.rstrip('/')}/apply/{job.id}"
    lines += ["", f"👉 Apply here: {apply_url}", ""]
    lines.append(" ".join(tag for tag in ["#hiring", "#jobs", _hashtag(job.title)] if tag))
    return "\n".join(lines)


# -------------------------------------------------------------- publishers


class MockLinkedInPublisher:
    mode = "mock"

    def publish(self, text: str) -> PublishResult:
        if settings.LINKEDIN_MOCK_DELAY_SECONDS:
            time.sleep(settings.LINKEDIN_MOCK_DELAY_SECONDS)  # feels like a real network call
        post_id = f"urn:li:share:demo-{uuid.uuid4().hex[:12]}"
        logger.info("[mock] LinkedIn post %s:\n%s", post_id, text)
        return PublishResult(external_id=post_id, post_url=None)


# LinkedIn's Posts API reads `commentary` in its "little text" format, where
# these characters are markup and must be backslash-escaped to show literally.
_LITTLE_TEXT_RESERVED = re.compile(r"([\\|{}@\[\]()<>#*_~])")


def escape_little_text(text: str) -> str:
    return _LITTLE_TEXT_RESERVED.sub(r"\\\1", text)


class LinkedInApiPublisher:
    mode = "api"

    def __init__(self, access_token: str, organization_id: str = "", api_version: str = "",
                 client: httpx.Client | None = None, author_type: str = "organization",
                 visibility: str = "CONNECTIONS", person_id: str | None = None):
        author_type = (author_type or "organization").lower()
        if author_type not in ("organization", "person"):
            raise LinkedInPublishError("LINKEDIN_AUTHOR_TYPE must be 'organization' or 'person'.")
        if not access_token:
            raise LinkedInPublishError("LinkedIn is not connected: set LINKEDIN_ACCESS_TOKEN.")
        if author_type == "organization" and not organization_id:
            raise LinkedInPublishError(
                "LinkedIn is not connected: set LINKEDIN_ACCESS_TOKEN and LINKEDIN_ORGANIZATION_ID."
            )
        visibility = (visibility or "CONNECTIONS").upper()
        if author_type == "person" and visibility not in PERSON_VISIBILITIES:
            raise LinkedInPublishError("LINKEDIN_VISIBILITY must be CONNECTIONS or PUBLIC.")

        self.access_token = access_token
        self.organization_id = organization_id
        self.api_version = api_version or default_api_version()
        self.author_type = author_type
        # Company-page posts can only be public.
        self.visibility = visibility if author_type == "person" else "PUBLIC"
        self.person_id = person_id  # known already for connected accounts
        self.client = client or http_client()

    def _author_urn(self) -> str:
        if self.author_type == "organization":
            return f"urn:li:organization:{self.organization_id}"
        if self.person_id:
            return f"urn:li:person:{self.person_id}"
        # The token belongs to one member; their ID is the OpenID "sub" claim.
        try:
            res = self.client.get(LINKEDIN_USERINFO_URL, headers={"Authorization": f"Bearer {self.access_token}"})
        except httpx.HTTPError as exc:
            raise LinkedInPublishError(f"Could not reach LinkedIn: {exc}") from exc
        if res.status_code != 200 or not res.json().get("sub"):
            raise LinkedInPublishError(
                f"Could not read the LinkedIn profile for this token ({res.status_code}). "
                "Make sure it has the openid and profile scopes."
            )
        return f"urn:li:person:{res.json()['sub']}"

    def publish(self, text: str) -> PublishResult:
        body = {
            "author": self._author_urn(),
            "commentary": escape_little_text(text),
            "visibility": self.visibility,
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        # If LinkedIn has retired (or not yet released) the version, step back
        # a month at a time instead of failing.
        for step in range(VERSION_FALLBACKS + 1):
            version = _months_back(self.api_version, step)
            headers = {
                "Authorization": f"Bearer {self.access_token}",
                "LinkedIn-Version": version,
                "X-Restli-Protocol-Version": "2.0.0",
                "Content-Type": "application/json",
            }
            try:
                res = self.client.post(LINKEDIN_POSTS_URL, json=body, headers=headers)
            except httpx.HTTPError as exc:
                raise LinkedInPublishError(f"Could not reach LinkedIn: {exc}") from exc
            if not (res.status_code == 426 and "NONEXISTENT_VERSION" in res.text):
                break

        if res.status_code != 201:
            raise LinkedInPublishError(f"LinkedIn rejected the post ({res.status_code}): {res.text[:300]}")

        post_id = res.headers.get("x-restli-id", "")
        url = f"https://www.linkedin.com/feed/update/{post_id}/" if post_id else None
        return PublishResult(external_id=post_id, post_url=url)


def get_publisher():
    if settings.LINKEDIN_MODE == "api":
        return LinkedInApiPublisher(
            settings.LINKEDIN_ACCESS_TOKEN,
            settings.LINKEDIN_ORGANIZATION_ID,
            settings.LINKEDIN_API_VERSION,
            author_type=settings.LINKEDIN_AUTHOR_TYPE,
            visibility=settings.LINKEDIN_VISIBILITY,
        )
    return MockLinkedInPublisher()


def _publisher_for_job(db, job_id: uuid.UUID):
    """The recruiter's connected account if they have one, else LINKEDIN_MODE."""
    job = db.get(Job, job_id)
    connection = (
        db.query(LinkedInConnection).filter(LinkedInConnection.user_id == job.recruiter_id).first()
        if job else None
    )
    if connection is None:
        return settings.LINKEDIN_MODE, None
    return "profile", connection


def linkedin_enabled() -> bool:
    return settings.LINKEDIN_MODE in ("mock", "api")


# ------------------------------------------------------------ job workflow


def create_pending_post(db, job: Job, company_name: str | None) -> LinkedInPost:
    template = db.get(JobTemplate, job.template_id) if job.template_id else None
    post = LinkedInPost(
        job_id=job.id,
        status=LinkedInPostStatus.PENDING,
        mode=settings.LINKEDIN_MODE,
        post_text=build_post_text(job, company_name, template),
    )
    db.add(post)
    return post


def fail_interrupted_posts() -> None:
    """
    Publishing runs in memory, so a restart can leave a post "pending" for good.
    Mark those failed at startup so the recruiter gets a Retry button. They are
    not republished automatically: LinkedIn may already have accepted them.
    Assumes a single backend process.
    """
    db = SessionLocal()
    try:
        db.query(LinkedInPost).filter(LinkedInPost.status == LinkedInPostStatus.PENDING).update(
            {
                "status": LinkedInPostStatus.FAILED,
                "error": "Interrupted by a server restart. Check LinkedIn before retrying, in case it was published.",
            }
        )
        db.commit()
    finally:
        db.close()


def publish_job_post(job_id: uuid.UUID) -> None:
    """
    Background task: publish the job's pending LinkedIn post. Runs after the
    API response is sent, with its own DB session. Failures are stored on the
    post (status=failed + error) so the recruiter can see them and retry; they
    never affect the job itself.
    """
    db = SessionLocal()
    try:
        post = db.query(LinkedInPost).filter(LinkedInPost.job_id == job_id).first()
        if post is None or post.status != LinkedInPostStatus.PENDING:
            return

        post.attempts += 1
        mode, connection = _publisher_for_job(db, job_id)
        post.mode = mode
        try:
            if connection is None:
                publisher = get_publisher()
            elif connection.is_expired:
                raise LinkedInPublishError(
                    "Your LinkedIn connection has expired. Reconnect LinkedIn from the dashboard, then retry."
                )
            else:
                publisher = LinkedInApiPublisher(
                    decrypt(connection.access_token_encrypted),
                    api_version=settings.LINKEDIN_API_VERSION,
                    author_type="person",
                    visibility=settings.LINKEDIN_VISIBILITY,
                    person_id=connection.member_id,
                )
            post_text = post.post_text
            db.commit()  # don't hold a database connection while LinkedIn answers
            result = publisher.publish(post_text)
        except Exception as exc:  # any failure is recorded, not raised
            logger.warning("LinkedIn post for job %s failed: %s", job_id, exc)
            post.status = LinkedInPostStatus.FAILED
            post.error = str(exc)[:1000]
        else:
            post.status = LinkedInPostStatus.POSTED
            post.external_id = result.external_id
            post.post_url = result.post_url
            post.error = None
            post.posted_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.close()

