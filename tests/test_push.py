"""B2 Web Push: sending through a fake push service, gone subscriptions, the API.

The fake push service stands in for the browser vendor's server. The message
is decrypted with `http_ece` (a separate library from our code) using the
browser-side key, so the test proves a real browser could read it.
"""

from __future__ import annotations

import base64
import json
from dataclasses import replace
from datetime import date

import http_ece
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend import accounts, main
from backend.db import Alert, PushSubscription, make_session_factory
from backend.main import create_app
from backend.messaging import WebPushChannel, dispatch
from scripts.vapid_keys import make_keys


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class Browser:
    """The browser side of a subscription: its key pair and auth secret."""

    def __init__(self, endpoint: str):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = b"0123456789abcdef"
        self.endpoint = endpoint
        public = self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        self.p256dh = b64url(public)

    def subscription(self) -> dict:
        return {"endpoint": self.endpoint, "keys": {"p256dh": self.p256dh, "auth": b64url(self.auth)}}

    def read(self, body: bytes) -> dict:
        return json.loads(http_ece.decrypt(body, private_key=self.key, auth_secret=self.auth, version="aes128gcm"))


class FakeResponse:
    def __init__(self, status: int):
        self.status_code, self.reason, self.text, self.headers = status, "", "", {}


class FakePushService:
    """Records each POST; answers with the status set for its endpoint (default 201)."""

    def __init__(self, statuses: dict[str, int] | None = None):
        self.statuses = statuses or {}
        self.received: list[tuple[str, dict, bytes]] = []

    def post(self, endpoint, data=None, headers=None, timeout=None):
        self.received.append((endpoint, dict(headers or {}), data))
        return FakeResponse(self.statuses.get(endpoint, 201))


@pytest.fixture
def keys():
    return make_keys()


@pytest.fixture
def sessions():
    return make_session_factory("sqlite:///:memory:")


def user_with(session, *browsers: Browser):
    user, _ = accounts.new_user(workload="heavy", work_start=8, work_end=18)
    user.cell_lat, user.cell_lon = 19.07, 72.88
    session.add(user)
    session.flush()
    for b in browsers:
        session.add(PushSubscription(user_id=user.id, endpoint=b.endpoint, p256dh=b.p256dh, auth=b64url(b.auth)))
    session.commit()
    session.refresh(user)
    return user


def test_vapid_keys_have_the_shape_browsers_need(keys):
    public, private = keys
    assert len(base64.urlsafe_b64decode(public + "==")) == 65  # uncompressed P-256 point
    assert len(base64.urlsafe_b64decode(private + "=")) == 32


def test_push_is_encrypted_for_the_browser_and_signed(sessions, keys):
    browser = Browser("https://push.example.test/send/abc")
    service = FakePushService()
    channel = WebPushChannel(keys[0], keys[1], "mailto:ops@example.test", post=service)
    with sessions() as s:
        user = user_with(s, browser)
        alert = dispatch(s, [channel], user, "morning", date(2027, 4, 1), "am", "high", "Heat today", "Rest often.")
        assert alert.deliveries == {"push": "sent"}

    [(endpoint, headers, body)] = service.received
    assert endpoint == browser.endpoint
    assert headers["content-encoding"] == "aes128gcm"
    assert headers["ttl"] == "21600"
    assert headers["authorization"].startswith("vapid t=") and f"k={keys[0]}" in headers["authorization"]
    assert b"Heat today" not in body  # encrypted on the wire
    assert browser.read(body) == {"title": "Heat today", "body": "Rest often.", "url": "/#/alerts"}


@pytest.mark.parametrize("status", [404, 410])
def test_gone_subscription_is_deleted_and_others_still_get_it(sessions, keys, status):
    gone, alive = Browser("https://push.example.test/gone"), Browser("https://push.example.test/alive")
    service = FakePushService({gone.endpoint: status})
    channel = WebPushChannel(keys[0], keys[1], "mailto:ops@example.test", post=service)
    with sessions() as s:
        user = user_with(s, gone, alive)
        alert = dispatch(s, [channel], user, "morning", date(2027, 4, 1), "am", "high", "t", "b")
        assert alert.deliveries == {"push": "sent"}
        assert [p.endpoint for p in s.scalars(select(PushSubscription))] == [alive.endpoint]


def test_push_failure_is_recorded_not_raised(sessions, keys):
    browser = Browser("https://push.example.test/down")
    channel = WebPushChannel(keys[0], keys[1], "mailto:ops@example.test", post=FakePushService({browser.endpoint: 500}))
    with sessions() as s:
        user = user_with(s, browser)
        alert = dispatch(s, [channel], user, "morning", date(2027, 4, 1), "am", "high", "t", "b")
        assert alert.deliveries == {"push": "failed: push failed (500)"}
        assert s.scalar(select(func.count()).select_from(PushSubscription)) == 1  # kept: may recover


def test_channel_skips_users_without_a_browser(sessions, keys):
    channel = WebPushChannel(keys[0], keys[1], "mailto:x@example.test", post=FakePushService())
    with sessions() as s:
        assert not channel.ready_for(user_with(s))


# ------------------------------------------------------------------ API


@pytest.fixture
def push_client(settings, store, keys, monkeypatch):
    def no_network(*a, **kw):
        raise main.requests.ConnectionError("network disabled in tests")

    monkeypatch.setattr(main.requests, "get", no_network)
    monkeypatch.setattr(main.requests, "post", no_network)
    s = replace(settings, vapid_public_key=keys[0], vapid_private_key=keys[1])
    with TestClient(create_app(s, store)) as c:
        yield c


def sign_up(client) -> str:
    r = client.post("/api/users", json={"accept_privacy": True, "lat": 19.07, "lon": 72.88})
    assert r.status_code == 201, r.text
    return r.json()["token"]


def test_meta_gives_the_public_key_only(push_client, keys):
    meta = push_client.get("/api/meta").json()
    assert meta["channels"]["push"] is True
    assert meta["push_public_key"] == keys[0]
    assert keys[1] not in json.dumps(meta)


def test_subscribe_unsubscribe_and_delete_my_data(push_client):
    token = sign_up(push_client)
    auth = {"Authorization": f"Bearer {token}"}
    sub = Browser("https://push.example.test/me").subscription()

    assert push_client.post("/api/me/push", json=sub, headers=auth).status_code == 204
    assert push_client.post("/api/me/push", json=sub, headers=auth).status_code == 204  # idempotent
    assert push_client.get("/api/me", headers=auth).json()["push"] == {"devices": 1, "available": True}

    r = push_client.post("/api/me/push/remove", json={"endpoint": sub["endpoint"]}, headers=auth)
    assert r.status_code == 204
    assert push_client.get("/api/me", headers=auth).json()["push"]["devices"] == 0

    push_client.post("/api/me/push", json=sub, headers=auth)
    assert push_client.delete("/api/me", headers=auth).status_code == 204
    state_sessions = push_client.app.state.hs.sessions
    with state_sessions() as s:
        assert s.scalar(select(func.count()).select_from(PushSubscription)) == 0
        assert s.scalar(select(func.count()).select_from(Alert)) == 0


def test_subscribe_rejects_plain_http_and_needs_login(push_client):
    token = sign_up(push_client)
    sub = Browser("http://push.example.test/x").subscription()
    assert push_client.post("/api/me/push", json=sub, headers={"Authorization": f"Bearer {token}"}).status_code == 422
    assert push_client.post("/api/me/push", json=Browser("https://p.example.test/y").subscription()).status_code == 401


def test_subscribe_says_so_when_push_is_off(client):
    token = client.post("/api/users", json={"accept_privacy": True, "lat": 19.07, "lon": 72.88}).json()["token"]
    sub = Browser("https://push.example.test/off").subscription()
    r = client.post("/api/me/push", json=sub, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 503


@pytest.fixture
def client(settings, store):
    with TestClient(create_app(settings, store)) as c:
        yield c
