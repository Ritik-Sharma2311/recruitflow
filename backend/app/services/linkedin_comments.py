"""
Turning comments on a job's LinkedIn post into leads.

Someone who comments "interested, my email is ..." on the post has applied in
their own way, so each comment from another person becomes an applicant marked
"LinkedIn comment", with the comment as the cover note and any email, phone
number or LinkedIn link in the text filled in.

Where the comments come from:

* mock  (LINKEDIN_MODE=mock, or a post that was only ever simulated): a few
  made-up comments, clearly marked as demo, so the feature can be shown
  without a live LinkedIn account.
* api   (a real post): LinkedIn's Social Actions API. LinkedIn only lets an
  app read comments with the r_member_social_feed (personal posts) or
  r_organization_social_feed (company pages) permission, and the first one is
  "granted to select developers only". Without it LinkedIn answers 403 and we
  say so plainly instead of pretending.
* manual: the recruiter pastes comments in (always works, needs no permission).

LinkedIn returns only an anonymous member ID for each commenter (no name or
email), so API leads carry the comment text and little else; asking them to
use the apply link is the reliable way to get the rest.
"""
from __future__ import annotations

import logging
import urllib.parse
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import decrypt
from app.models.application import SOURCE_LINKEDIN_COMMENT
from app.models.job import Job
from app.models.linkedin import LinkedInConnection, LinkedInPost, LinkedInPostStatus
from app.services import intake
from app.services.linkedin import VERSION_FALLBACKS, _months_back, default_api_version, http_client

logger = logging.getLogger("linkedin_comments")

COMMENTS_URL = "https://api.linkedin.com/rest/socialActions/{urn}/comments"
PAGE_SIZE = 50
MAX_PAGES = 5


class CommentsError(Exception):
    """Reading comments failed; the message is shown to the recruiter."""


@dataclass
class RawComment:
    ref: str  # stable id, used to avoid importing the same comment twice
    text: str
    name: str | None = None
    profile_url: str | None = None
    actor: str | None = None
    created_ms: int | None = None


@dataclass
class SyncResult:
    source: str  # mock | api | manual
    fetched: int = 0
    created: int = 0
    duplicates: int = 0
    skipped: int = 0
    created_ids: list = field(default_factory=list)
    message: str = ""


# ------------------------------------------------------------------ sources


def mock_comments(post: LinkedInPost) -> list[RawComment]:
    key = post.external_id or str(post.id)
    samples = [
        ("Anita Verma", "Interested! You can reach me at anita.verma@example.com or +91 98765 43210. https://www.linkedin.com/in/anita-verma-demo", "https://www.linkedin.com/in/anita-verma-demo"),
        ("Rohan Mehta", "I have 4 years of experience in this area. Please share the details. rohan.mehta@example.com", None),
        ("Priya Nair", "Applied through the link. Would love to chat!", None),
        ("Karan Singh", "Is this open to remote candidates?", None),
    ]
    return [
        RawComment(ref=f"mock:{key}:{i}", text=text, name=name, profile_url=url, actor=f"urn:li:person:demo{i}")
        for i, (name, text, url) in enumerate(samples)
    ]


def _api_headers(token: str, version: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "LinkedIn-Version": version,
        "X-Restli-Protocol-Version": "2.0.0",
    }


def api_comments(post_urn: str, token: str, author_urn: str | None, client: httpx.Client | None = None) -> list[RawComment]:
    own_client = client is None
    client = client or http_client()
    url = COMMENTS_URL.format(urn=urllib.parse.quote(post_urn, safe=""))
    comments: list[RawComment] = []
    try:
        for page in range(MAX_PAGES):
            params = {"start": page * PAGE_SIZE, "count": PAGE_SIZE}
            for step in range(VERSION_FALLBACKS + 1):
                version = _months_back(settings.LINKEDIN_API_VERSION or default_api_version(), step)
                res = client.get(url, params=params, headers=_api_headers(token, version))
                if not (res.status_code == 426 and "NONEXISTENT_VERSION" in res.text):
                    break
            if res.status_code == 404:
                return comments  # LinkedIn answers 404 for a post with no comments
            if res.status_code in (401, 403):
                raise CommentsError(
                    "LinkedIn hasn't given this app permission to read comments "
                    f"({res.status_code}). Reading comments needs the r_member_social_feed permission "
                    "(r_organization_social_feed for a company page), which LinkedIn only grants to "
                    "approved developers. Meanwhile, use \"Paste comments\" to import them."
                )
            if res.status_code != 200:
                raise CommentsError(f"LinkedIn returned an error ({res.status_code}) when reading comments.")
            body = res.json()
            elements = body.get("elements") or []
            for el in elements:
                text = ((el.get("message") or {}).get("text") or "").strip()
                actor = el.get("actor")
                if not text or (author_urn and actor == author_urn):
                    continue
                comments.append(RawComment(
                    ref=f"li:{el.get('commentUrn') or el.get('id')}",
                    text=text,
                    actor=actor,
                    created_ms=(el.get("created") or {}).get("time"),
                ))
            total = (body.get("paging") or {}).get("total")
            if len(elements) < PAGE_SIZE or (total is not None and (page + 1) * PAGE_SIZE >= total):
                break
    except httpx.HTTPError as exc:
        raise CommentsError("Could not reach LinkedIn to read comments.") from exc
    except ValueError as exc:
        raise CommentsError("LinkedIn sent a reply we couldn't read.") from exc
    finally:
        if own_client:
            client.close()
    return comments


# -------------------------------------------------------------- the workflow


def _applicant_from_comment(comment: RawComment) -> intake.Applicant:
    contacts = intake.extract_contacts(comment.text)
    profile = None
    if comment.profile_url:
        try:
            profile = intake.clean_linkedin_url(comment.profile_url)
        except intake.InvalidApplicant:
            profile = None
    return intake.Applicant(
        name=intake.clean_text(comment.name, 120) or "LinkedIn member",
        email=contacts.get("email"),
        phone=contacts.get("phone"),
        linkedin_url=profile or contacts.get("linkedin_url"),
        cover_note=intake.clean_text(f"Commented on the LinkedIn post:\n\n{comment.text[:2000]}", 2100, multiline=True),
    )


def import_comments(db: Session, job: Job, comments: list[RawComment], source: str) -> SyncResult:
    result = SyncResult(source=source, fetched=len(comments))
    for comment in comments:
        ref = comment.ref
        if intake.find_duplicate(db, recruiter_id=job.recruiter_id, job=job, email=None, source_ref=ref):
            result.duplicates += 1
            continue
        applicant = _applicant_from_comment(comment)
        if applicant.email and intake.find_duplicate(
            db, recruiter_id=job.recruiter_id, job=job, email=applicant.email, source_ref=None
        ):
            result.duplicates += 1  # they already applied another way
            continue
        try:  # one commit per comment, so one clash doesn't undo the others
            application = intake.create_application(
                db,
                application_id=intake.new_application_id(),
                recruiter_id=job.recruiter_id,
                job=job,
                applicant=applicant,
                source=SOURCE_LINKEDIN_COMMENT,
                source_ref=ref,
                cv_path=None,
                cv_status="none",
            )
            application_id = application.id
            db.commit()
        except IntegrityError:
            db.rollback()
            result.duplicates += 1
            continue
        result.created += 1
        result.created_ids.append(application_id)
    return result


def sync_job_comments(db: Session, job: Job) -> SyncResult:
    post = db.query(LinkedInPost).filter(LinkedInPost.job_id == job.id).first()
    if post is None or post.status != LinkedInPostStatus.POSTED:
        raise CommentsError("This job's LinkedIn post hasn't been published yet, so there are no comments to read.")

    if post.mode == "mock":
        result = import_comments(db, job, mock_comments(post), "mock")
        result.message = "Demo comments imported (LinkedIn is in mock mode, so nothing was read from LinkedIn)."
        return result

    connection = db.query(LinkedInConnection).filter(LinkedInConnection.user_id == job.recruiter_id).first()
    if post.mode == "profile" and connection is not None:
        if connection.is_expired:
            raise CommentsError("Your LinkedIn connection has expired. Reconnect LinkedIn, then try again.")
        try:
            token = decrypt(connection.access_token_encrypted)
        except ValueError as exc:
            raise CommentsError("The saved LinkedIn sign-in can't be read. Reconnect LinkedIn, then try again.") from exc
        author = f"urn:li:person:{connection.member_id}"
    elif settings.LINKEDIN_ACCESS_TOKEN:
        token = settings.LINKEDIN_ACCESS_TOKEN
        author = (
            f"urn:li:organization:{settings.LINKEDIN_ORGANIZATION_ID}"
            if settings.LINKEDIN_AUTHOR_TYPE.lower() == "organization" else None
        )
    else:
        raise CommentsError("LinkedIn isn't connected, so comments can't be read.")
    if not post.external_id:
        raise CommentsError("This post has no LinkedIn ID to read comments from.")

    comments = api_comments(post.external_id, token, author)
    result = import_comments(db, job, comments, "api")
    result.message = f"Read {result.fetched} comment(s) from LinkedIn."
    return result


def parse_pasted(text: str, job_id: uuid.UUID) -> list[RawComment]:
    """
    Pasted comments, one per line: "Name | comment" or "Name | profile link | comment".
    Lines without a "|" are treated as a comment from an unnamed member.
    """
    comments, unnamed_repeats = [], {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split("|")]
        name, profile, body = None, None, line
        if len(parts) == 2:
            name, body = parts
        elif len(parts) >= 3:
            name, profile, body = parts[0], parts[1], " | ".join(parts[2:])
        if not body:
            continue
        key = f"{job_id}|{name}|{body}"
        if not name:  # two people can both write just "Interested"
            unnamed_repeats[body] = unnamed_repeats.get(body, 0) + 1
            key += f"#{unnamed_repeats[body]}"
        digest = uuid.uuid5(uuid.NAMESPACE_URL, key)
        comments.append(RawComment(ref=f"paste:{digest}", text=body, name=name or None, profile_url=profile or None))
    return comments
