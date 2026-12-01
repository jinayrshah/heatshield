"""Telegram adapter, webhook, and a morning alert reaching a linked chat. No network."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend import bot as botmod
from backend import main, messaging
from backend.bot import TelegramAPI, TelegramError, handle_update, parse_update, reply_payload
from backend.conversation import Button, Conversation, Reply
from backend.db import User, make_session_factory
from backend.jobs import run_tick
from backend.messaging import TelegramChannel, WebChannel
from tests.conftest import KURLA, local_today

CHAT = 777001
SECRET = "test-secret_123"


class FakeAPI:
    """Records Bot API calls instead of sending them."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def call(self, method, payload):
        self.calls.append((method, payload))
        return {}

    def sent(self) -> list[dict]:
        return [p for m, p in self.calls if m == "sendMessage"]


def message(text=None, chat=CHAT, chat_type="private", location=None, update_id=1):
    msg = {"message_id": 1, "chat": {"id": chat, "type": chat_type}}
    if text is not None:
        msg["text"] = text
    if location:
        msg["location"] = {"latitude": location[0], "longitude": location[1]}
    return {"update_id": update_id, "message": msg}


def callback(data, chat=CHAT):
    return {
        "update_id": 2,
        "callback_query": {"id": "cb1", "data": data, "message": {"message_id": 5, "chat": {"id": chat, "type": "private"}}},
    }


@pytest.fixture
def sessions():
    return make_session_factory("sqlite:///:memory:")


@pytest.fixture
def conversation(sessions, store, settings):
    hit = {"label": "Kurla, Mumbai (L ward)", "lat": KURLA[0], "lon": KURLA[1]}
    return Conversation(sessions, store, settings, geocode=lambda q: [hit], clock=lambda: local_today(10))


# ------------------------------------------------------------ parsing


def test_parse_text_location_and_button():
    inc, cb = parse_update(message("/now"))
    assert (inc.channel, inc.sender_id, inc.text, cb) == ("telegram", str(CHAT), "/now", None)
    inc, _ = parse_update(message(location=(19.1, 72.9)))
    assert inc.location == (19.1, 72.9)
    inc, cb = parse_update(callback("work:heavy"))
    assert (inc.button, cb) == ("work:heavy", "cb1")


def test_group_chats_and_other_updates_are_ignored():
    assert parse_update(message("/now", chat_type="group")) is None
    assert parse_update({"update_id": 3, "edited_message": {}}) is None


def test_reply_payload_buttons_location_and_plain():
    p = reply_payload("1", Reply("Pick", [[Button("a", "A"), Button("b", "B")]]))
    assert p["reply_markup"]["inline_keyboard"] == [[{"text": "A", "callback_data": "a"}, {"text": "B", "callback_data": "b"}]]
    p = reply_payload("1", Reply("Where?", ask_location=True))
    assert p["reply_markup"]["keyboard"][0][0]["request_location"] is True
    assert reply_payload("1", Reply("Hi"))["reply_markup"] == {"remove_keyboard": True}


def test_callback_data_fits_telegram_limit():
    # Telegram allows at most 64 bytes of callback_data.
    from backend import conversation as conv

    ids = [b.id for r in [conv._hours_reply(), conv._new_reply(), conv.Reply("", conv._work_buttons())] for row in r.buttons for b in row]
    assert ids and all(len(i.encode()) <= 64 for i in ids)


# ------------------------------------------------------ full flows over the adapter


def test_sign_up_over_telegram_updates(conversation, sessions):
    api = FakeAPI()
    handle_update(conversation, api, message("/start"))
    handle_update(conversation, api, message("Kurla"))
    handle_update(conversation, api, callback("work:heavy"))
    handle_update(conversation, api, callback("hours:8-18"))
    handle_update(conversation, api, callback("new:no"))
    handle_update(conversation, api, callback("agree"))
    assert ("answerCallbackQuery", {"callback_query_id": "cb1"}) in api.calls
    assert all(p["chat_id"] == str(CHAT) for p in api.sent())
    assert "signed up" in api.sent()[-1]["text"]
    with sessions() as s:
        assert s.scalar(select(User)).telegram_chat_id == str(CHAT)


def test_a_failed_callback_ack_does_not_stop_the_reply(conversation):
    class FlakyAPI(FakeAPI):
        def call(self, method, payload):
            if method == "answerCallbackQuery":
                raise TelegramError("answerCallbackQuery failed (Timeout)")
            return super().call(method, payload)

    api = FlakyAPI()
    handle_update(conversation, api, callback("unwell:no"))
    assert api.sent()


def test_api_errors_never_contain_the_token(monkeypatch):
    def boom(url, **kw):
        raise botmod.requests.ConnectionError(f"failed {url}")

    monkeypatch.setattr(botmod.requests, "post", boom)
    with pytest.raises(TelegramError) as err:
        TelegramAPI("123:SECRET").call("sendMessage", {})
    assert "SECRET" not in str(err.value)


# --------------------------------------------------------------- webhook


@pytest.fixture
def client(settings, store, monkeypatch):
    def no_network(*a, **kw):
        raise main.requests.ConnectionError("network disabled in tests")

    monkeypatch.setattr(main.requests, "get", no_network)
    monkeypatch.setattr(main.requests, "post", no_network)
    s = replace(settings, telegram_bot_token="123:abc", telegram_webhook_secret=SECRET)
    with TestClient(main.create_app(s, store)) as c:
        c.app.state.hs.telegram_api = FakeAPI()
        yield c


def test_webhook_rejects_wrong_secret_or_header(client):
    url = f"/api/telegram/webhook/{SECRET}"
    good = {"X-Telegram-Bot-Api-Secret-Token": SECRET}
    assert client.post("/api/telegram/webhook/wrong", json=message("/help"), headers=good).status_code == 404
    assert client.post(url, json=message("/help")).status_code == 404
    assert client.post(url, json=message("/help"), headers={"X-Telegram-Bot-Api-Secret-Token": "nope"}).status_code == 404
    assert client.app.state.hs.telegram_api.sent() == []


def test_webhook_answers_a_message(client):
    r = client.post(
        f"/api/telegram/webhook/{SECRET}", json=message("/help"), headers={"X-Telegram-Bot-Api-Secret-Token": SECRET}
    )
    assert r.status_code == 200
    [sent] = client.app.state.hs.telegram_api.sent()
    assert sent["chat_id"] == str(CHAT) and "/now" in sent["text"]


def test_webhook_is_off_without_a_secret(settings, store):
    with TestClient(main.create_app(replace(settings, telegram_bot_token="123:abc"), store)) as c:
        assert c.post("/api/telegram/webhook/", json={}).status_code in (404, 405)
        assert c.post("/api/telegram/webhook/x", json={}, headers={"X-Telegram-Bot-Api-Secret-Token": "x"}).status_code == 404


# ------------------------------------------- morning alert to a linked chat


def test_morning_alert_reaches_a_chat_linked_by_code(sessions, store, settings, conversation, monkeypatch):
    with sessions() as s:
        s.add(User(token_hash="h", cell_lat=19.09, cell_lon=72.89, area_label="Kurla", telegram_link_code="link1"))
        s.commit()
    handle_update(conversation, FakeAPI(), message("/start link1"))

    posted = []

    class OK:
        status_code = 200

        def json(self):
            return {"ok": True}

    monkeypatch.setattr(messaging.requests, "post", lambda url, **kw: posted.append(kw["json"]) or OK())
    result = run_tick(sessions, [WebChannel(), TelegramChannel("123:abc")], store, settings, now=local_today(6, 30))
    assert result["ok"] and result["sent"] >= 1
    assert posted and posted[0]["chat_id"] == str(CHAT)
    assert posted[0]["text"].startswith("Today's heat risk:")


# ------------------------------------------------------------ database rule


def test_a_telegram_chat_belongs_to_one_account(sessions):
    with sessions() as s:
        s.add_all([User(token_hash="a", cell_lat=0, cell_lon=0), User(token_hash="b", cell_lat=0, cell_lon=0)])
        s.commit()  # many accounts without Telegram are fine
        s.add_all([User(token_hash="c", cell_lat=0, cell_lon=0, telegram_chat_id="9"), User(token_hash="d", cell_lat=0, cell_lon=0, telegram_chat_id="9")])
        with pytest.raises(IntegrityError):
            s.commit()
