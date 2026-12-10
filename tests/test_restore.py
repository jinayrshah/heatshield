"""Getting an account back on a new device without a password: the bot's /web
command sends a one-use link; the website swaps it for a new token."""

from dataclasses import replace
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from backend.conversation import Conversation
from backend.main import create_app
from tests.conftest import local_today
from tests.test_conversation import KURLA_HIT, Clock, say, sign_up, text_of


@pytest.fixture
def setup(settings, store):
    settings = replace(settings, public_url="https://heat.example.test")
    app = create_app(settings, store)
    with TestClient(app) as client:
        sessions = app.state.hs.sessions
        clock = Clock(local_today(9))
        bot = Conversation(sessions, store, settings, geocode=lambda q: [KURLA_HIT], clock=clock)
        yield client, bot, clock


def code_from(replies) -> str:
    text = text_of(replies)
    assert "https://heat.example.test/#/alerts?restore=" in text
    return text.split("restore=", 1)[1].split()[0]


def test_web_link_opens_the_account_once(setup):
    client, bot, _ = setup
    sign_up(bot)
    code = code_from(say(bot, "/web"))

    r = client.post("/api/restore", json={"code": code})
    assert r.status_code == 200
    token = r.json()["token"]
    assert r.json()["user"]["area_label"]
    assert client.get("/api/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200

    # One use only.
    assert client.post("/api/restore", json={"code": code}).status_code == 400


def test_web_link_expires(setup):
    client, bot, clock = setup
    sign_up(bot)
    code = code_from(say(bot, "/web"))
    clock.at = clock.at + timedelta(minutes=16)
    # The API uses the real clock, so expire the code by moving its stored time back instead.
    from backend.db import User

    with client.app.state.hs.sessions() as s:
        user = s.query(User).one()
        user.restore_expires = user.restore_expires - timedelta(days=1)
        s.commit()
    assert client.post("/api/restore", json={"code": code}).status_code == 400


def test_restoring_signs_out_the_old_token(setup):
    client, bot, _ = setup
    r = client.post("/api/users", json={"accept_privacy": True, "lat": 19.07, "lon": 72.88})
    old = r.json()["token"]
    with client.app.state.hs.sessions() as s:
        from backend.db import User

        s.query(User).one().telegram_chat_id = "555001"
        s.commit()
    code = code_from(say(bot, "/web"))
    new = client.post("/api/restore", json={"code": code}).json()["token"]
    assert client.get("/api/me", headers={"Authorization": f"Bearer {old}"}).status_code == 401
    assert client.get("/api/me", headers={"Authorization": f"Bearer {new}"}).status_code == 200


def test_unknown_code_and_rate_limit(setup):
    client, _, _ = setup
    codes = [client.post("/api/restore", json={"code": f"nope{i}"}).status_code for i in range(11)]
    assert codes[:10] == [400] * 10 and codes[10] == 429


def test_web_needs_sign_up_and_a_site_address(settings, store):
    bot = Conversation(__import__("backend.db", fromlist=["x"]).make_session_factory("sqlite:///:memory:"), store, settings,
                       geocode=lambda q: [KURLA_HIT], clock=Clock(local_today(9)))
    assert "not signed up" in text_of(say(bot, "/web"))
    sign_up(bot)
    assert "not set up" in text_of(say(bot, "/web"))
