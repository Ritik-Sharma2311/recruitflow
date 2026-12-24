# RecruitFlow — Recruiter CRM / Mini ATS

A multi-user recruitment CRM (Applicant Tracking System): recruiters post jobs
and manage applicants through a hiring pipeline. Applicants don't need an
account: they apply on a public form, email the hiring address, or comment on
the job's LinkedIn post, and every one of them lands in the recruiter's inbox. Built as a portfolio-grade project that's also
meant to be usable by real recruiters.

This maps directly to the original brief:

| Note | Where it lives |
|---|---|
| CRM — service, Job Portal | Whole app: recruiter dashboard + public job page |
| Live on website | React SPA (frontend) + FastAPI REST API (backend) |
| LinkedIn templates → Portal | `JobTemplate` model — recruiters save a reusable job-post template and spin up new postings from it |
| Applicants apply to ongoing jobs | Public job list and apply form, no login; recruiter-only accounts |
| Pull details from website forms and LinkedIn comments | Apply form fields, LinkedIn comment import (API where allowed, pasted otherwise) |
| Applicants and CVs reach the admin inbox | Gmail mailbox watcher + one inbox for every source |
| No CV: still show the candidate | Profile card (form details, LinkedIn link, "Apply with LinkedIn") so everything is in one place |
| CV → Job application → Entries | `Application` row per applicant (CV optional), linked to the job and its source |
| Hire checkpoints in system | `PipelineStage` model — Applied → Screening → Interview → Offer → Hired/Rejected, customizable per job |
| Shouldn't allow malicious logins | Failed-login tracking, account lockout, per-IP rate limiting on `/login` |

> Note on "LinkedIn templates": this does **not** scrape or pull live data from
> LinkedIn (no public API exists for that, and scraping would violate their
> terms). It's a template a recruiter defines once — e.g. styled after a
> typical LinkedIn job-post format — and reuses to create jobs faster.

## UI highlights

- **Drag-and-drop pipeline board**: each job's candidates sit in stage
  columns (Applied → Screening → Interview → Offer → Hired/Rejected); drag a
  card to move it. Moves update instantly and roll back if the server refuses.
- **Recruiter dashboard**: stats, searchable job cards with applicant counts
  and LinkedIn status, and a "Post a job" drawer with custom pipeline stages
  and reusable templates.
- **LinkedIn preview**: the auto-generated post shown as a LinkedIn-style
  card with live publishing status.
- **Candidate experience**: job search with filters, an apply modal with
  drag-and-drop CV upload and clear security messages, and a stage progress
  tracker for every application.
- A calm, professional light theme (one brand colour, neutral greys), toast
  notifications, skeleton loading states, and a
  responsive layout that works on phones.

## Tech stack

- **Frontend**: React 18 + React Router, Vite, Axios, Tailwind CSS
- **Backend**: Python, FastAPI, SQLAlchemy 2.0
- **Database**: PostgreSQL (psycopg3 driver)
- **Auth**: JWT (PyJWT), bcrypt password hashing (passlib)
- **Rate limiting**: slowapi
- **Containerization**: Docker + docker-compose

## Data model

```
User (recruiters only)
 ├─ JobTemplate (recruiter-owned, reusable job-post template)
 ├─ Job (posted by a recruiter, optionally from a template)
 │   ├─ PipelineStage (ordered checkpoints: Applied, Screening, ...)
 │   ├─ LinkedInPost (auto-created post: text, status, LinkedIn post ID)
 │   └─ Application (applicant details, source, cv_file_path?, current_stage_id)
 │        └─ ApplicationStageHistory (audit trail of every stage move)
 └─ LoginAttempt (every login attempt, success or fail — brute-force detection)
```

## API overview

- `POST /api/auth/signup`, `POST /api/auth/login`
- `POST/GET /api/job-templates`
- `POST /api/jobs`, `GET /api/jobs` (open jobs), `GET /api/jobs/mine`, `GET /api/jobs/{id}`
- Public, no login: `GET /api/public/jobs/{id}`, `POST /api/public/jobs/{id}/apply`
  (multipart form, CV optional), `GET /api/public/linkedin/start` + `/profile` (Apply with LinkedIn)
- `GET /api/inbox` (all sources; `?source=`, `?unassigned=true`), `GET /api/inbox/status`, `POST /api/inbox/sync`
- `PATCH /api/applications/{id}/assign` (file an inbox lead under a job)
- `POST /api/jobs/{id}/linkedin/comments/sync`, `POST /api/jobs/{id}/linkedin/comments/import`
- `GET /api/applications/job/{job_id}`
- `GET /api/applications/job/{job_id}/stages`
- `PATCH /api/applications/{id}/stage` (move a candidate to a different checkpoint)
- `GET /api/analytics/overview`, `GET /api/analytics/jobs/{job_id}/funnel`
- `GET /api/jobs/{job_id}/linkedin`, `POST /api/jobs/{job_id}/linkedin/retry`

Interactive API docs are auto-generated at `/docs` once the backend is running.

## Automatic LinkedIn posting

When a recruiter posts a job, RecruitFlow creates a LinkedIn post for it
automatically. Nobody has to copy the job to LinkedIn by hand.

- The post text follows a LinkedIn-style job-post layout: title and company,
  location and employment type, description, skills and seniority from the
  job template (if one was used), an "Apply here" link back to RecruitFlow,
  and hashtags.
- Publishing runs as a background task after the job is saved, so the
  recruiter never waits on LinkedIn and a LinkedIn outage can't block job
  creation. A failed post is marked `failed` with the error and can be
  retried from the job page.
- The job page shows a preview of the post with its live status.

`LINKEDIN_MODE` in `backend/.env` picks how posts are published:

| Mode | What happens |
|---|---|
| `mock` (default) | LinkedIn is simulated: the post gets a demo ID and nothing leaves the server. For development and demos. |
| `api` | Posts to the company's LinkedIn page through LinkedIn's Posts API. Needs a LinkedIn developer app approved for organization posting, an access token with the `w_organization_social` scope (`LINKEDIN_ACCESS_TOKEN`) and the page's numeric ID (`LINKEDIN_ORGANIZATION_ID`). |
| `off` | No LinkedIn posts. |

### Connect LinkedIn (per recruiter)

Each recruiter can connect their own LinkedIn account from the dashboard
(**Connect LinkedIn** button, standard OAuth 2.0). After that, every job they
post is published to their LinkedIn profile automatically. Recruiters never
handle tokens or settings.

How it works: the button sends the recruiter to LinkedIn's consent page with a
signed, 10-minute `state`; LinkedIn redirects back to
`/api/linkedin/callback` with a code; the backend swaps it for an access token
(server to server, with the app's client secret), reads the member ID from
`/v2/userinfo`, and stores the token **encrypted** (Fernet) per recruiter.
Expired connections show a Reconnect prompt; Disconnect deletes the token.

Setup, done once by whoever runs RecruitFlow:

1. Create an app at linkedin.com/developers and add the self-serve products
   **Share on LinkedIn** and **Sign In with LinkedIn using OpenID Connect**
   (scopes `openid profile w_member_social`, no LinkedIn review needed).
2. In the app's **Auth** tab, add `http://localhost:8000/api/linkedin/callback`
   as an authorized redirect URL, and copy the Client ID and Client Secret.
3. Put them in `backend/.env` as `LINKEDIN_CLIENT_ID` and
   `LINKEDIN_CLIENT_SECRET`, then `docker compose up -d --force-recreate backend`.

`LINKEDIN_VISIBILITY` is `CONNECTIONS` (default) or `PUBLIC`; LinkedIn's API
has no "only me" option. Recruiters who haven't connected follow
`LINKEDIN_MODE` (simulated posts by default).

The older server-wide token settings (`LINKEDIN_ACCESS_TOKEN`,
`LINKEDIN_AUTHOR_TYPE`, `LINKEDIN_ORGANIZATION_ID`) still work for `api` mode,
e.g. to post every job to one company page once LinkedIn approves that.

`api` mode publishes a company-page feed post announcing the job. Native
listings in LinkedIn's Jobs tab use LinkedIn's separate Job Posting API,
which LinkedIn opens only to approved partners; the publisher is a single
class, so that can be added once access is granted.

## Security notes (anti-malicious-login)

- Every login attempt is logged (`login_attempts` table) with email + IP.
- After 5 consecutive failed attempts, the account is locked for 15 minutes
  (both configurable via `.env`).
- The `/api/auth/login` route is additionally rate-limited to 10 requests/minute
  per IP, independent of which email is being targeted (guards against
  distributed password-spraying).
- Passwords are always bcrypt-hashed, never stored or logged in plain text.

This is a solid MVP baseline — for production you'd add things like CAPTCHA on
repeated failures, email verification enforcement, and refresh tokens.

## Security notes (malicious file uploads)

Recruiters are a classic target for malware delivered as fake resumes, so CV
uploads get real checks, not just a client-supplied label:

- **Magic-byte / file-signature check**: the file's actual first bytes are
  verified against what it claims to be (PDF/DOC/DOCX). The browser's
  `Content-Type` header is attacker-controlled and never trusted alone — a
  `virus.exe` renamed to `resume.pdf` is rejected.
- **Size cap** (5MB default) enforced while reading, so an oversized upload
  can't exhaust memory/disk first.
- **Mandatory malware scan, fail-closed.** Every CV is scanned, and nothing
  is served until its scan says clean. Three modes (`CV_SCAN_MODE`):
  - `s3` (default): the CV goes to a private S3 bucket and AWS GuardDuty
    Malware Protection scans it. The scan is asynchronous, so a new CV shows
    as "scanning" for a few seconds. GuardDuty tags the object; only an
    explicit `NO_THREATS_FOUND` counts as clean. Anything else (no tag yet,
    an error, an unknown value) stays blocked, and a CV that is never
    scanned is marked failed after 15 minutes. Infected files are deleted.
  - `api`: the CV is sent to a hosted scanning API (Cloudmersive) and is only
    accepted on an explicit clean answer. A virus hit or an unreadable reply is
    rejected (400); a missing key, a rejected key, a busy or unreachable
    service refuses the upload (503). Needs `CLOUD_SCAN_API_KEY`; nothing
    heavy runs on the server.
  - `clamav`: local disk plus a clamd daemon, scanned before the file is
    saved (an infected upload is refused outright). Start the scanner with
    `docker compose --profile clamav up -d`.

  `GET /health` reports whether the scanner/storage is reachable.
- **No static file serving**: CVs are never exposed at a guessable/public
  URL. They're served through `GET /api/applications/{id}/cv`, which checks
  the requester is the recruiter who owns the applicant, and always forces a download (`Content-Disposition:
  attachment` + `X-Content-Type-Options: nosniff`) so nothing can render
  inline in the browser.
- Stored filenames are server-generated (`uuid + extension-from-verified-type`),
  never derived from the user's original filename — closes off path-traversal
  tricks via a crafted filename.

## Running it

### Option A — Docker (recommended)

```bash
cd backend && cp .env.example .env   # set a random SECRET_KEY (32+ characters) or the server won't start
cd ..
docker compose up --build
```

- Backend: http://localhost:8000 (docs at `/docs`)
- Frontend: http://localhost:5173
- Postgres: localhost:5432
- CV scanning: set the `S3_BUCKET` and AWS values in `backend/.env` (see
  `.env.example`), or `CV_SCAN_MODE=api` with a `CLOUD_SCAN_API_KEY`. Without
  one of them, CV uploads are refused. To scan locally instead, set
  `CV_SCAN_MODE=clamav` and run
  `docker compose --profile clamav up -d` (the first boot takes a few
  minutes while ClamAV downloads its virus database).

### Option B — manual

```bash
# Backend
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # point DATABASE_URL at your local Postgres
# CV uploads need a scanner: either the S3 settings in .env, or ClamAV
# (CV_SCAN_MODE=clamav, CLAMD_HOST=localhost, and run
#   docker compose --profile clamav up -d clamav)
uvicorn app.main:app --reload

# Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

### Running tests

```bash
cd backend
pip install -r requirements-dev.txt
pytest -q
```

The suite runs against a temporary SQLite database, a fake clamd client, a
fake S3 bucket, a mocked scanning API and LinkedIn's mock mode, so it needs neither Postgres,
ClamAV, AWS nor LinkedIn. It covers auth (lockout, rate
limiting, login logging), jobs and templates, the full apply flow, every
CV rejection path (spoofed type, fake .docx, oversized, infected, scan
error, scanner down), the S3/GuardDuty scan flow (pending, clean, infected,
failed, timeout), CV download permissions, stage moves, analytics and
LinkedIn auto-posting (including the real API publisher against a fake
HTTP transport).

Tables are auto-created on backend startup for development
(`Base.metadata.create_all`). Switch to Alembic migrations before any real
production deployment.

## What's built vs. what's next

**Built and tested end-to-end** (backend verified with an automated
signup → login → post job → apply with CV → move pipeline stage → analytics
smoke test):
- Recruiter auth with lockout + rate limiting (applicants have no accounts)
- Job posting + reusable templates
- Public application flow with optional CV upload, validated by file signature
  (tested: a spoofed "fake.pdf" is correctly rejected), served only through
  an authorized download endpoint (tested: a stranger can't fetch someone
  else's CV)
- Configurable hiring pipeline with audit history
- Basic analytics (totals + per-job funnel)
- React frontend covering all of the above

**Good next additions**:
- Email verification on signup
- Recruiter-defined custom pipeline stages via the UI (API already supports it)
- Resume parsing (auto-extract candidate name/skills from the CV)
- Notifications (email the applicant when their stage changes)
- Pagination/search/filter on the candidates table for jobs with many applicants
- Deploy: backend to Render/Railway, frontend to Vercel/Netlify, DB to a managed Postgres

## Where applicants come from

Every source ends up as the same `Application` row (with a `source` of
`website`, `email` or `linkedin_comment`) and shows up in **Inbox**.

- **Website form** (`/apply/{job}`): name, email, phone, LinkedIn link, company,
  experience, location, notice period, note, and an optional CV. Open to
  anyone, so it is rate limited per IP (`PUBLIC_APPLY_RATE_LIMIT`), has a hidden
  honeypot field, and runs every CV through the same type, size, signature and
  malware checks. "Apply with LinkedIn" fills in a name and email that LinkedIn
  has confirmed (scopes `openid profile email` only; the LinkedIn token is
  discarded straight away).
- **Email**: set `GMAIL_ADDRESS` and a Gmail *app password*
  (`GMAIL_APP_PASSWORD`). The server checks the inbox every
  `INBOX_POLL_SECONDS` (or when you click "Check mailbox"). Each human email
  becomes a lead: sender as name and email, phone and LinkedIn link picked out
  of the text, the first PDF/Word attachment scanned like any CV. Mail that
  names one of your open jobs is filed under it; the rest waits in the inbox to
  be filed by hand. Newsletters, auto-replies and no-reply senders are skipped.
  A message stays unread (and is retried) while the scanner is down. Set
  `INBOX_RECRUITER_EMAIL` if there is more than one recruiter.
  `INBOX_START_DATE` (YYYY-MM-DD) leaves older unread mail alone.

Recruiters can close and reopen a job from its page, and delete an applicant
together with their CV. Set `SIGNUP_CODE` to stop strangers creating accounts.
After pulling new dependencies, run `docker compose up -d --build -V`.
- **LinkedIn comments**: "Sync comments" on a job adds each commenter as an
  applicant, with the comment as the note and any email, phone or profile
  link in it filled in. LinkedIn only allows apps to read comments with the
  `r_member_social_feed` permission (`r_organization_social_feed` for company
  pages), which it grants to approved developers only; without it LinkedIn
  answers 403 and the button says so. Once LinkedIn approves it, add the scope
  to `LINKEDIN_EXTRA_SCOPES` and reconnect. Until then **Paste comments**
  imports comments copied from LinkedIn. In `LINKEDIN_MODE=mock` the sync adds
  clearly labelled demo comments.
- **No CV?** The applicant's profile card still shows everything known (contact
  details, LinkedIn link, the comment or email they sent) with a ready-made
  "ask for a CV" email. LinkedIn does not allow reading arbitrary profiles, so
  the LinkedIn link is a link, not scraped data.
