"""
Automatic LinkedIn posting for new jobs.

When a recruiter creates a job, a post is built from a LinkedIn-style job
template and published in the background, so nobody has to copy the job to
LinkedIn by hand.

Two publishers, chosen by LINKEDIN_MODE:
- "mock" (default): simulates LinkedIn. Nothing leaves the server; the post
  gets a fake ID. Used for local development and demos.
- "api": publishes a post to the company's LinkedIn page through LinkedIn's
  Posts API. Needs a LinkedIn developer app approved for organization posting,
  an access token with the w_organization_social scope, and the
  organization's numeric ID. Note: this creates a company-page feed post
  announcing the job. Native listings in LinkedIn's Jobs tab use a separate
  Job Posting API that LinkedIn only opens to approved partners.
- "off": no LinkedIn posts are created.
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
from app.db.session import SessionLocal
from app.models.job import Job, JobTemplate
from app.models.linkedin import LinkedInPost, LinkedInPostStatus
from app.models.user import User

logger = logging.getLogger("linkedin")

LINKEDIN_POSTS_URL = "https://api.linkedin.com/rest/posts"
MAX_DESCRIPTION_CHARS = 1200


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

    apply_url = f"{settings.PUBLIC_APP_URL.rstrip('/')}/jobs?job={job.id}"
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

    def __init__(self, access_token: str, organization_id: str, api_version: str,
                 client: httpx.Client | None = None):
        if not access_token or not organization_id:
            raise LinkedInPublishError(
                "LinkedIn is not connected: set LINKEDIN_ACCESS_TOKEN and LINKEDIN_ORGANIZATION_ID."
            )
        self.access_token = access_token
        self.organization_id = organization_id
        self.api_version = api_version
        self.client = client or httpx.Client(timeout=15)

    def publish(self, text: str) -> PublishResult:
        body = {
            "author": f"urn:li:organization:{self.organization_id}",
            "commentary": escape_little_text(text),
            "visibility": "PUBLIC",
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "LinkedIn-Version": self.api_version,
            "X-Restli-Protocol-Version": "2.0.0",
            "Content-Type": "application/json",
        }
        try:
            res = self.client.post(LINKEDIN_POSTS_URL, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise LinkedInPublishError(f"Could not reach LinkedIn: {exc}") from exc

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
        )
    return MockLinkedInPublisher()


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
        post.mode = settings.LINKEDIN_MODE
        try:
            result = get_publisher().publish(post.post_text)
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


def company_name_for(db, job: Job) -> str | None:
    recruiter = db.get(User, job.recruiter_id)
    return recruiter.company_name if recruiter else None
