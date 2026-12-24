"""Login tokens, the signing key, and input that used to break things."""
import time
from email.message import EmailMessage
from urllib.parse import parse_qs, urlparse

import pytest

from app.core.config import Settings, settings
from app.services import gmail_inbox


def test_linkedin_state_is_not_a_login_token(client, recruiter, monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "cid")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "secret")
    url = client.get("/api/linkedin/connect", headers=recruiter).json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    res = client.get("/api/inbox", headers={"Authorization": f"Bearer {state}"})
    assert res.status_code == 401


@pytest.mark.parametrize("key", ["change-me-in-production", "replace-with-a-long-random-string", "short"])
def test_a_known_or_short_secret_key_is_refused(key):
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(SECRET_KEY=key)


def test_hostile_html_mail_is_read_quickly():
    msg = EmailMessage()
    msg.set_content("<script" * 20_000, subtype="html")
    started = time.time()
    gmail_inbox._body_text(msg)
    assert time.time() - started < 2


def test_html_mail_keeps_text_and_drops_scripts():
    msg = EmailMessage()
    msg.set_content('<style type="x">a{}</style><p>Hi <b>there</b></p><script>alert(1)</script> bye', subtype="html")
    assert gmail_inbox._body_text(msg).split() == ["Hi", "there", "bye"]
