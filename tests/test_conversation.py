"""The channel-neutral chat core, driven with a fake sender and a fake clock.

No network: the forecast is the recorded sample and geocoding is stubbed.
"""

from datetime import timedelta

import pytest
from sqlalchemy import select

from backend.content import NO_SIGNS_STEPS
from backend.conversation import STATE_TTL, Conversation, Incoming, parse_hours
from backend.db import Alert, Conversation as ConversationRow, User, make_session_factory
from backend.weather import cell_of
from tests.conftest import KURLA, local_today

CHAT = "555001"
KURLA_HIT = {"label": "Kurla, Mumbai (L ward)", "lat": KURLA[0], "lon": KURLA[1]}


class Clock:
    def __init__(self, at):
        self.at = at

    def __call__(self):
        return self.at


@pytest.fixture
def sessions():
    return make_session_factory("sqlite:///:memory:")


@pytest.fixture
def clock():
    return Clock(local_today(10))


@pytest.fixture
def places():
    return {"kurla": [KURLA_HIT], "nowhere": []}


@pytest.fixture
def bot(sessions, store, settings, clock, places):
    def geocode(q):
        return places.get(q.lower(), [KURLA_HIT, {"label": "Andheri, Mumbai (K/E ward)", "lat": 19.115, "lon": 72.87}])

    return Conversation(sessions, store, settings, geocode=geocode, clock=clock)


def say(bot, text=None, button=None, location=None, sender=CHAT):
    replies = bot.handle(Incoming("telegram", sender, text=text, button=button, location=location))
    assert replies, "every message must get an answer"
    return replies


def text_of(replies) -> str:
    return "\n".join(r.text for r in replies)


def buttons_of(replies) -> list[str]:
    return [b.id for r in replies for row in r.buttons for b in row]


def users(sessions) -> list[User]:
    with sessions() as s:
        return list(s.scalars(select(User)))


def sign_up(bot, **answers):
    say(bot, "/start")
    say(bot, answers.get("place", "Kurla"))
    say(bot, button=f"work:{answers.get('work', 'heavy')}")
    say(bot, answers.get("hours", "8 to 6"))
    say(bot, button=answers.get("new", "new:no"))
    return say(bot, button="agree")


# ------------------------------------------------------------------ sign-up


def test_sign_up_by_typing_the_area(bot, sessions):
    first = say(bot, "/start")
    assert first[-1].ask_location
    assert "work" in text_of(say(bot, "Kurla")).lower()
    hours_q = say(bot, button="work:moderate")
    assert "hours:8-18" in buttons_of(hours_q)
    assert "new:yes" in buttons_of(say(bot, "8am - 6pm"))
    privacy = say(bot, button="new:yes")
    assert "never your exact location" in text_of(privacy) and buttons_of(privacy) == ["agree", "cancel"]
    done = say(bot, button="agree")
    assert "signed up" in text_of(done)

    [u] = users(sessions)
    assert (u.telegram_chat_id, u.workload, u.work_start, u.work_end) == (CHAT, "moderate", 8, 18)
    assert u.area_label == "Kurla, Mumbai (L ward)"
    assert u.new_to_heat_until is not None and u.token_hash and u.telegram_link_code
    # Consent is recorded with the privacy-notice version (A5, DPDP Act 2023).
    from backend.accounts import POLICY_VERSION

    assert u.consent_at is not None and u.policy_version == POLICY_VERSION


def test_shared_location_is_stored_as_a_1km_cell_not_the_exact_point(bot, sessions):
    exact = (19.08763, 72.88671)
    say(bot, "/start")
    say(bot, location=exact)
    say(bot, button="work:heavy")
    say(bot, button="hours:6-14")
    say(bot, button="new:no")
    say(bot, button="agree")
    [u] = users(sessions)
    assert (u.cell_lat, u.cell_lon) == cell_of(*exact) != exact
    assert u.area_label.endswith("ward)")  # named from the ward, not the coordinates
    with sessions() as s:
        assert all(str(exact[0]) not in str(c.data) for c in s.scalars(select(ConversationRow)))


def test_several_places_found_asks_which_one(bot, sessions):
    say(bot, "/start")
    pick = say(bot, "Station")
    assert buttons_of(pick) == ["place:0", "place:1"]
    assert "work" in text_of(say(bot, button="place:1")).lower()
    say(bot, button="work:light")
    say(bot, "9-17")
    say(bot, button="new:no")
    say(bot, button="agree")
    assert users(sessions)[0].area_label.startswith("Andheri")


def test_unknown_place_and_bad_hours_ask_again(bot, sessions):
    say(bot, "/start")
    assert "could not find" in text_of(say(bot, "nowhere"))
    say(bot, "Kurla")
    say(bot, button="work:heavy")
    assert "could not read" in text_of(say(bot, "all day"))
    assert "could not read" in text_of(say(bot, "18 to 8"))
    assert "new:yes" in buttons_of(say(bot, "7 to 3"))


def test_cancel_at_privacy_note_saves_nothing(bot, sessions):
    say(bot, "/start")
    say(bot, "Kurla")
    say(bot, button="work:heavy")
    say(bot, "8-18")
    say(bot, button="new:no")
    assert "Nothing was saved" in text_of(say(bot, button="cancel"))
    assert users(sessions) == []
    with sessions() as s:
        assert s.scalars(select(ConversationRow)).all() == []


def test_start_again_when_already_signed_up(bot):
    sign_up(bot)
    assert "already signed up" in text_of(say(bot, "/start"))


@pytest.mark.parametrize(
    "text,expected",
    [
        ("8-18", (8, 18)),
        ("8 to 6", (8, 18)),
        ("8am - 6pm", (8, 18)),
        ("08:00-18:00", (8, 18)),
        ("6 to 2", (6, 14)),
        ("12pm-8pm", (12, 20)),
        ("9 to 9", (9, 21)),
        ("12 to 8", (12, 20)),
        ("18 to 8", None),
        ("13pm-2pm", None),
        ("all day", None),
    ],
)
def test_parse_hours(text, expected):
    assert parse_hours(text) == expected


# ------------------------------------------------------------- link by code


def test_start_with_code_links_a_web_account_once(bot, sessions):
    with sessions() as s:
        s.add(User(token_hash="h", cell_lat=19.09, cell_lon=72.89, area_label="Kurla", telegram_link_code="code123"))
        s.commit()
    assert "Connected" in text_of(say(bot, "/start code123"))
    assert users(sessions)[0].telegram_chat_id == CHAT
    assert "expired" in text_of(say(bot, "/start code123", sender="999"))


def test_linking_moves_the_chat_off_an_older_account(bot, sessions):
    sign_up(bot)
    with sessions() as s:
        s.add(User(token_hash="web", cell_lat=19.09, cell_lon=72.89, area_label="Dadar", telegram_link_code="c2"))
        s.commit()
    say(bot, "/start c2")
    by_label = {u.area_label: u.telegram_chat_id for u in users(sessions)}
    assert by_label == {"Kurla, Mumbai (L ward)": "", "Dadar": CHAT}


# ---------------------------------------------------------------- commands


def test_commands_need_sign_up_first(bot):
    for cmd in ("/now", "/today", "/outlook", "/plan", "/settings", "/pause"):
        assert "not signed up" in text_of(say(bot, cmd))


def test_now_today_outlook(bot):
    sign_up(bot)
    now = text_of(say(bot, "/now"))
    assert now.startswith("Heat risk now:") and "WBGT" in now and "108" in now
    today = text_of(say(bot, "/today"))
    assert today.startswith("Today's heat risk:") and "Peak heat stress" in today
    outlook = text_of(say(bot, "/outlook"))
    assert outlook.count(" °C at ") >= 5 and "/today" in outlook


def test_plan_gives_best_windows(bot):
    sign_up(bot)
    question = say(bot, "/plan")
    assert "plan:2" in buttons_of(question)
    assert "Best times for a 2-hour job" in text_of(say(bot, button="plan:2"))
    say(bot, "/plan")
    assert "1 to 14" in text_of(say(bot, "a lot"))
    assert "Best times for a 3-hour job" in text_of(say(bot, "3"))


def test_help_and_unknown_text_never_answer_freely(bot):
    assert "/start" in text_of(say(bot, "hello"))
    sign_up(bot)
    reply = text_of(say(bot, "I have a headache, what medicine should I take?"))
    assert "/unwell" in reply and "108" in reply
    assert "/now" in text_of(say(bot, "/help"))
    assert "do not know that command" in text_of(say(bot, "/dance"))


def test_unwell_flow_first_yes_is_an_emergency(bot):
    first = say(bot, "/unwell")
    assert "108" in text_of(first) and buttons_of(first) == ["unwell:yes", "unwell:no"]
    result = text_of(say(bot, button="unwell:yes"))
    assert "heat stroke" in result and "Call 108 or 112 now" in result


def test_unwell_flow_all_no_gives_the_same_steps_as_the_web(bot):
    say(bot, "/unwell")
    say(bot, button="unwell:no")
    say(bot, button="unwell:no")
    result = text_of(say(bot, button="unwell:no"))
    assert "No warning signs right now." in result
    assert all(step in result for step in NO_SIGNS_STEPS)


def test_unwell_steps_match_the_web_page():
    from pathlib import Path
    import re

    src = (Path(__file__).parent.parent / "web" / "src" / "pages" / "Safety.tsx").read_text()
    block = src.split("No warning signs right now.", 1)[1].split("</ol>", 1)[0]
    assert re.findall(r"<li>(.*?)</li>", block) == NO_SIGNS_STEPS


def test_settings_change_work_hours_and_alerts(bot, sessions):
    sign_up(bot)
    menu = say(bot, "/settings")
    assert "Hours: 08:00 to 18:00" in text_of(menu) and "set:work" in buttons_of(menu)
    say(bot, button="set:work")
    assert "Work: light" in text_of(say(bot, button="work:light"))
    say(bot, "/settings")
    say(bot, button="set:hours")
    say(bot, "7 to 3")
    say(bot, "/settings")
    say(bot, button="set:alerts")
    toggled = say(bot, button="alert:peak")
    assert "Peak heat reminder: off" in [b.label for r in toggled for row in r.buttons for b in row]
    say(bot, button="alert:done")
    say(bot, "/settings")
    say(bot, button="set:new")
    say(bot, button="new:yes")
    [u] = users(sessions)
    assert (u.workload, u.work_start, u.work_end, u.peak_reminders, u.morning_alerts) == ("light", 7, 15, False, True)
    assert u.new_to_heat_until is not None


def test_settings_change_place(bot, sessions):
    sign_up(bot)
    say(bot, "/settings")
    say(bot, button="set:place")
    say(bot, "Station")
    assert "Place: Andheri" in text_of(say(bot, button="place:1"))


def test_pause_and_resume(bot, sessions):
    sign_up(bot)
    say(bot, "/pause")
    assert users(sessions)[0].paused
    say(bot, "/resume")
    assert not users(sessions)[0].paused


def test_stop_deletes_everything_after_confirming(bot, sessions):
    sign_up(bot)
    with sessions() as s:
        u = s.scalar(select(User))
        s.add(Alert(user_id=u.id, kind="morning", local_date=local_today(6).date(), title="t", body="b"))
        s.commit()
    assert "Nothing" not in text_of(say(bot, "/stop"))
    assert "nothing was deleted" in text_of(say(bot, button="stop:no"))
    assert len(users(sessions)) == 1

    say(bot, "/stop")
    assert "deleted" in text_of(say(bot, button="stop:yes"))
    assert users(sessions) == []
    with sessions() as s:
        assert s.scalars(select(Alert)).all() == []
        assert s.scalars(select(ConversationRow)).all() == []
    assert "Nothing is stored" in text_of(say(bot, "/stop"))


def test_a_command_interrupts_a_flow(bot):
    say(bot, "/start")
    say(bot, "Kurla")
    assert "/now" in text_of(say(bot, "/help"))
    assert "Welcome to HeatShield" in text_of(say(bot, button="work:heavy"))  # flow was dropped


def test_unfinished_flow_expires(bot, clock, sessions):
    say(bot, "/start")
    say(bot, "Kurla")
    clock.at += STATE_TTL + timedelta(minutes=1)
    assert "took too long" in text_of(say(bot, button="work:heavy"))
    assert users(sessions) == []
    assert "/start" in text_of(say(bot, button="work:heavy"))  # back to the idle reply


def test_web_delete_also_removes_chat_state(sessions, bot):
    from backend import accounts

    sign_up(bot)
    say(bot, "/settings")  # leaves a conversation row
    with sessions() as s:
        accounts.delete_account(s, s.scalar(select(User)))
    with sessions() as s:
        assert s.scalars(select(ConversationRow)).all() == []
