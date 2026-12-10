"""Chat conversations, independent of any one messaging app.

A chat adapter (Telegram today, WhatsApp later) turns what arrived into an
`Incoming` and sends back the `Reply` list that `Conversation.handle` returns.
All wording lives here or in `messaging.py`; adapters only translate formats.

State for multi-step flows (sign-up, settings, /plan, /unwell, /stop) is kept in
the `conversations` table, keyed by (channel, sender). A command always starts
over, and an unfinished flow expires after STATE_TTL.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session, sessionmaker

from heatshield.forecast import ForecastError

from . import accounts, wards
from .config import Settings
from .content import EMERGENCY_NUMBERS, NO_SIGNS_STEPS, SYMPTOM_FLOW
from .db import Conversation as ConversationRow
from .db import User
from .jobs import user_view
from .messaging import (
    DISCLAIMER,
    link_telegram,
    render_morning,
    render_now,
    render_outlook,
    render_plan,
    render_settings,
)
from .service import WORKLOAD_INFO, WORKLOADS, current_row, plan_windows
from .weather import ForecastStore

STATE_TTL = timedelta(minutes=30)
PLAN_EARLIEST, PLAN_LATEST = 6, 20
EMERGENCY = "Emergency: call " + " or ".join(e["number"] for e in EMERGENCY_NUMBERS) + "."
FORECAST_DOWN = "The weather forecast could not be fetched. Please try again in a few minutes."

HELP = "\n".join(
    [
        "HeatShield sends a heat warning each morning, with work and rest times for your work.",
        "",
        "/now  heat risk this hour",
        "/today  today's work and rest times",
        "/outlook  the next 7 days",
        "/plan  best time for a job",
        "/unwell  someone feels ill in the heat",
        "/settings  place, work, hours, alerts",
        "/web  open your account on the website",
        "/pause  stop alerts for now, /resume  start again",
        "/stop  delete all your data",
        "",
        EMERGENCY,
    ]
)
PRIVACY = (
    "HeatShield stores your area (to about 1 km, never your exact location), your work type and hours, "
    "and this chat's number, only to send you alerts. It is guidance, not medical advice. "
    "Alerts are kept 90 days. An account unused for a year is deleted after one warning. "
    "You can delete everything at any time with /stop."
)
HOUR_CHOICES = [("6 am to 2 pm", 6, 14), ("8 am to 6 pm", 8, 18), ("9 am to 9 pm", 9, 21), ("2 pm to 10 pm", 14, 22)]


@dataclass(frozen=True)
class Incoming:
    """One thing a person sent: text, a shared location, or a button press."""

    channel: str
    sender_id: str
    text: str | None = None
    location: tuple[float, float] | None = None
    button: str | None = None


@dataclass(frozen=True)
class Button:
    id: str
    label: str


@dataclass
class Reply:
    text: str
    buttons: list[list[Button]] = field(default_factory=list)  # rows of buttons
    ask_location: bool = False  # offer a "share my location" button


Geocoder = Callable[[str], list[dict]]


def parse_hours(text: str) -> tuple[int, int] | None:
    """Read working hours such as "8-18", "8 to 6", "8am - 6pm" or "08:00-18:00"."""
    m = re.fullmatch(
        r"\s*(\d{1,2})(?::00)?\s*(am|pm)?\s*(?:-|–|to)\s*(\d{1,2})(?::00)?\s*(am|pm)?\s*", text.lower()
    )
    if not m:
        return None
    start, s_ap, end, e_ap = int(m.group(1)), m.group(2), int(m.group(3)), m.group(4)

    def to24(h: int, ap: str | None) -> int:
        if ap == "am":
            return 0 if h == 12 else h
        if ap == "pm":
            return h if h == 12 else h + 12
        return h

    if (s_ap and start > 12) or (e_ap and end > 12):
        return None
    start, end = to24(start, s_ap), to24(end, e_ap)
    if not e_ap and start <= 12 and end <= start and start < end + 12 <= 24:
        end += 12  # "8 to 6" means 8 am to 6 pm
    if not 0 <= start < end <= 24:
        return None
    return start, end


def _work_buttons() -> list[list[Button]]:
    return [[Button(f"work:{w}", WORKLOAD_INFO[w]["label"])] for w in WORKLOADS]


def _work_question() -> str:
    lines = ["What kind of work do you do?"]
    lines += [f"{WORKLOAD_INFO[w]['label']}: {WORKLOAD_INFO[w]['examples']}" for w in WORKLOADS]
    return "\n".join(lines)


def _hours_reply() -> Reply:
    return Reply(
        "What are your usual working hours? Tap one, or type them, for example 8 to 6.",
        [[Button(f"hours:{a}-{b}", label)] for label, a, b in HOUR_CHOICES],
    )


def _new_reply() -> Reply:
    return Reply(
        "Are you new to working in the heat? Say yes for your first two weeks of hot work, "
        "or after a week or more away.",
        [[Button("new:yes", "Yes, new to it"), Button("new:no", "No, used to it")]],
    )


def _place_reply() -> Reply:
    return Reply(
        "Where do you work? Share your location, or type the area, for example Kurla or Dadar.",
        ask_location=True,
    )


class Conversation:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        store: ForecastStore,
        settings: Settings,
        geocode: Geocoder | None = None,
        clock: Callable[[], datetime] | None = None,
    ):
        self.sessions = sessions
        self.store = store
        self.settings = settings
        self.geocode = geocode or wards.search
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def clock(self) -> datetime:
        """Now, in UTC (SQLite drops time zones, so everything stored is UTC)."""
        return self._clock().astimezone(timezone.utc)

    # ------------------------------------------------------------------ entry

    def handle(self, msg: Incoming) -> list[Reply]:
        with self.sessions() as session:
            conv = self._conversation(session, msg)
            user = self._user(session, msg)
            if user is not None:
                user.last_active_at = self.clock()
                user.inactivity_warned_at = None
            replies = self._route(session, conv, user, msg)
            gone = inspect(conv)
            if not (gone.deleted or gone.was_deleted or conv in session.deleted):  # /stop, cancel
                conv.updated_at = self.clock()
            session.commit()
            return replies

    def _conversation(self, session: Session, msg: Incoming) -> ConversationRow:
        conv = session.scalar(
            select(ConversationRow).where(
                ConversationRow.channel == msg.channel, ConversationRow.sender_id == msg.sender_id
            )
        )
        if conv is None:
            conv = ConversationRow(channel=msg.channel, sender_id=msg.sender_id, state="", data={})
            session.add(conv)
        return conv

    def _user(self, session: Session, msg: Incoming) -> User | None:
        if msg.channel == "telegram":
            return session.scalar(select(User).where(User.telegram_chat_id == msg.sender_id))
        if msg.channel == "whatsapp":
            return session.scalar(select(User).where(User.whatsapp_number == msg.sender_id))
        return None

    def _set(self, conv: ConversationRow, state: str, **data) -> None:
        conv.state = state
        conv.data = data

    def _route(self, session: Session, conv: ConversationRow, user: User | None, msg: Incoming) -> list[Reply]:
        text = (msg.text or "").strip()
        if text.startswith("/"):
            command, _, arg = text.partition(" ")
            command = command.split("@", 1)[0].lower()  # "/now@HeatShieldBot" in groups
            self._set(conv, "")
            return self._command(session, conv, user, msg, command, arg.strip())

        if conv.state:
            updated = conv.updated_at
            if updated is not None and updated.tzinfo is None:
                updated = updated.replace(tzinfo=timezone.utc)
            if updated is not None and self.clock() - updated > STATE_TTL:
                self._set(conv, "")
                start = "/settings" if user else "/start"
                return [Reply(f"Sorry, that took too long and I lost track. Please send {start} to begin again.")]
            return self._step(session, conv, user, msg)

        if user is None:
            return [Reply("Welcome to HeatShield. Send /start to sign up for heat alerts.\n" + EMERGENCY)]
        return [Reply("I did not understand that. I can only answer the commands below.\n\n" + HELP)]

    # --------------------------------------------------------------- commands

    def _command(
        self, session: Session, conv: ConversationRow, user: User | None, msg: Incoming, command: str, arg: str
    ) -> list[Reply]:
        if command == "/start":
            return self._start(session, conv, user, msg, arg)
        if command == "/help":
            return [Reply(HELP)]
        if command == "/unwell":
            return self._unwell_question(conv, 0)
        if command == "/stop":
            if user is None:
                session.delete(conv)
                return [Reply("Nothing is stored for you. Send /start any time to sign up.")]
            self._set(conv, "stop")
            return [
                Reply(
                    "This deletes your account, your settings and all your alerts. You will get no more messages. Are you sure?",
                    [[Button("stop:yes", "Yes, delete everything"), Button("stop:no", "No, keep it")]],
                )
            ]
        if user is None:
            return [Reply("You have not signed up yet. Send /start to begin.")]
        if command == "/now":
            return self._now(user)
        if command == "/today":
            return self._today(user)
        if command == "/outlook":
            return self._outlook(user)
        if command == "/plan":
            self._set(conv, "plan")
            return [
                Reply(
                    "How many hours does the job take?",
                    [[Button(f"plan:{h}", f"{h} h") for h in (1, 2, 3)], [Button(f"plan:{h}", f"{h} h") for h in (4, 6, 8)]],
                )
            ]
        if command == "/settings":
            return self._settings_menu(conv, user)
        if command == "/web":
            return self._web_link(user)
        if command == "/pause":
            user.paused = True
            return [Reply("Alerts are paused. Send /resume to start them again.")]
        if command == "/resume":
            user.paused = False
            return [Reply("Alerts are on again.")]
        return [Reply("I do not know that command.\n\n" + HELP)]

    def _web_link(self, user: User) -> list[Reply]:
        if site := self.settings.public_url:
            code = accounts.new_restore_code(user, self.clock())
            return [
                Reply(
                    f"Open this link to see your alerts and settings on the website:\n{site}/#/alerts?restore={code}\n\n"
                    f"It works once, for {accounts.RESTORE_MINUTES} minutes. Do not share it. "
                    "Opening it signs the website out on your other phones."
                )
            ]
        return [Reply("The website link is not set up on this server yet.")]

    def _start(self, session: Session, conv: ConversationRow, user: User | None, msg: Incoming, code: str) -> list[Reply]:
        if code and msg.channel == "telegram":
            linked = link_telegram(session, code, msg.sender_id)
            if linked is None:
                return [Reply("That link has expired or was already used. Open the HeatShield website and tap Connect Telegram again.")]
            return [Reply(f"Connected. Alerts for {linked.area_label} will also come here.\n\n" + HELP)]
        if user is not None:
            return [Reply("You are already signed up.\n\n" + HELP)]
        self._set(conv, "signup_place", flow="signup")
        intro = Reply(
            "Welcome to HeatShield. Each morning I will tell you how risky the heat is for your work, "
            "and when to rest. Four quick questions first."
        )
        return [intro, _place_reply()]

    def _forecast(self, user: User):
        return user_view(user, self.store, self.settings, self.clock())

    def _now(self, user: User) -> list[Reply]:
        try:
            fc, _, rows, _ = self._forecast(user)
        except ForecastError:
            return [Reply(FORECAST_DOWN)]
        return [Reply(render_now(user, current_row(rows, self.clock()), fc.stale))]

    def _today(self, user: User) -> list[Reply]:
        try:
            fc, today, rows, days = self._forecast(user)
        except ForecastError:
            return [Reply(FORECAST_DOWN)]
        day = next((d for d in days if d["date"] == today.isoformat()), None)
        if day is None:
            return [Reply("No forecast for today yet. Try again in a few minutes.")]
        title, body = render_morning(user, day, rows)
        if fc.stale:
            body += "\nBased on an earlier forecast: the latest update could not be fetched."
        return [Reply(f"{title}\n\n{body}")]

    def _outlook(self, user: User) -> list[Reply]:
        try:
            _, today, _, days = self._forecast(user)
        except ForecastError:
            return [Reply(FORECAST_DOWN)]
        days = [d for d in days if d["date"] >= today.isoformat()][:7]
        return [Reply(render_outlook(user, days))]

    # ------------------------------------------------------------------ steps

    def _step(self, session: Session, conv: ConversationRow, user: User | None, msg: Incoming) -> list[Reply]:
        state = conv.state
        if state.startswith("unwell:"):
            return self._unwell_answer(conv, int(state.split(":", 1)[1]), msg)
        if state == "stop":
            return self._stop_answer(session, conv, user, msg)
        if state == "plan" and user is not None:
            return self._plan_answer(conv, user, msg)
        if state == "settings" and user is not None:
            return self._settings_choice(conv, user, msg)
        if state == "alerts" and user is not None:
            return self._alerts_choice(conv, user, msg)
        if state.endswith("_place"):
            return self._place_answer(session, conv, user, msg)
        if state.endswith("_work"):
            return self._work_answer(conv, user, msg)
        if state.endswith("_hours"):
            return self._hours_answer(conv, user, msg)
        if state.endswith("_new"):
            return self._new_answer(conv, user, msg)
        if state == "signup_agree":
            return self._agree_answer(session, conv, msg)
        self._set(conv, "")
        return [Reply(HELP)]

    def _next(self, conv: ConversationRow, user: User | None, step: str, **updates) -> list[Reply]:
        """Store an answer and move on: sign-up asks the next question, settings stops."""
        data = {**conv.data, **updates}
        if data.get("flow") == "settings" and user is not None:
            self._set(conv, "")
            return [Reply("Saved.\n\n" + render_settings(user, self._today_for(user)))]
        order = ["signup_place", "signup_work", "signup_hours", "signup_new", "signup_agree"]
        nxt = order[order.index(step) + 1]
        self._set(conv, nxt, **data)
        if nxt == "signup_work":
            return [Reply(_work_question(), _work_buttons())]
        if nxt == "signup_hours":
            return [_hours_reply()]
        if nxt == "signup_new":
            return [_new_reply()]
        return [Reply(PRIVACY, [[Button("agree", "I agree"), Button("cancel", "Cancel")]])]

    def _today_for(self, user: User):
        return self.clock().astimezone(ZoneInfo(user.tz)).date()

    def _place_answer(self, session: Session, conv: ConversationRow, user: User | None, msg: Incoming) -> list[Reply]:
        if msg.location is not None:
            lat, lon = msg.location
            label = None
        elif msg.button and msg.button.startswith("place:"):
            options = conv.data.get("options") or []
            i = int(msg.button.split(":", 1)[1])
            if not 0 <= i < len(options):
                return [_place_reply()]
            lat, lon, label = options[i]["lat"], options[i]["lon"], options[i]["label"]
        elif msg.text and len(msg.text.strip()) >= 2:
            hits = self.geocode(msg.text.strip()[:80])
            if not hits:
                return [
                    Reply(
                        "I could not find that place. Try a nearby station or area name, or share your location.",
                        ask_location=True,
                    )
                ]
            if len(hits) > 1:
                options = [{"label": h["label"], "lat": h["lat"], "lon": h["lon"]} for h in hits[:5]]
                conv.data = {**conv.data, "options": options}
                return [
                    Reply(
                        "Which one?",
                        [[Button(f"place:{i}", o["label"][:60])] for i, o in enumerate(options)],
                    )
                ]
            lat, lon, label = hits[0]["lat"], hits[0]["lon"], hits[0]["label"]
        else:
            return [_place_reply()]

        try:
            fc = self.store.get(lat, lon)
        except ForecastError:
            return [Reply(FORECAST_DOWN + " Your answers so far are kept for 30 minutes.")]
        # Keep only the forecast cell (about 1 km), never the exact point sent.
        place = {"lat": fc.lat, "lon": fc.lon, "tz": fc.tz, "label": label}
        if conv.data.get("flow") == "settings" and user is not None:
            accounts.apply_location(user, fc, label if label is not None else "")
            return self._next(conv, user, conv.state)
        data = {k: v for k, v in conv.data.items() if k != "options"}
        conv.data = data
        return self._next(conv, user, conv.state, place=place)

    def _work_answer(self, conv: ConversationRow, user: User | None, msg: Incoming) -> list[Reply]:
        choice = (msg.button or "").removeprefix("work:")
        if not choice and msg.text:
            typed = msg.text.strip().lower().replace(" ", "_")
            choice = next((w for w in WORKLOADS if w == typed or WORKLOAD_INFO[w]["label"].lower() == msg.text.strip().lower()), "")
        if choice not in WORKLOADS:
            return [Reply("Please tap one of the buttons.\n\n" + _work_question(), _work_buttons())]
        if conv.data.get("flow") == "settings" and user is not None:
            user.workload = choice
        return self._next(conv, user, conv.state, workload=choice)

    def _hours_answer(self, conv: ConversationRow, user: User | None, msg: Incoming) -> list[Reply]:
        hours = None
        if msg.button and msg.button.startswith("hours:"):
            a, b = msg.button.split(":", 1)[1].split("-")
            hours = int(a), int(b)
        elif msg.text:
            hours = parse_hours(msg.text)
        if hours is None:
            reply = _hours_reply()
            reply.text = "Sorry, I could not read those hours. " + reply.text
            return [reply]
        if conv.data.get("flow") == "settings" and user is not None:
            user.work_start, user.work_end = hours
        return self._next(conv, user, conv.state, hours=list(hours))

    def _new_answer(self, conv: ConversationRow, user: User | None, msg: Incoming) -> list[Reply]:
        answer = msg.button or (msg.text or "").strip().lower()
        if answer in ("new:yes", "yes", "y"):
            new = True
        elif answer in ("new:no", "no", "n"):
            new = False
        else:
            return [_new_reply()]
        if conv.data.get("flow") == "settings" and user is not None:
            accounts.set_new_to_heat(user, new)
        return self._next(conv, user, conv.state, new_to_heat=new)

    def _agree_answer(self, session: Session, conv: ConversationRow, msg: Incoming) -> list[Reply]:
        if msg.button == "cancel":
            session.delete(conv)
            return [Reply("Cancelled. Nothing was saved. Send /start if you change your mind.")]
        if msg.button != "agree" and (msg.text or "").strip().lower() not in ("i agree", "agree", "yes"):
            return [Reply(PRIVACY, [[Button("agree", "I agree"), Button("cancel", "Cancel")]])]
        d = conv.data
        place, hours = d["place"], d["hours"]
        user, _token = accounts.new_user(
            workload=d["workload"],
            work_start=hours[0],
            work_end=hours[1],
            telegram_link_code=secrets.token_urlsafe(12),
        )
        if msg.channel == "telegram":
            user.telegram_chat_id = msg.sender_id
        elif msg.channel == "whatsapp":
            user.whatsapp_number = msg.sender_id
        user.cell_lat, user.cell_lon, user.tz = place["lat"], place["lon"], place["tz"]
        user.area_label = (place.get("label") or "").strip()
        if not user.area_label:
            ward = wards.ward_at(place["lat"], place["lon"])
            user.area_label = f"{ward['areas']} ({ward['ward']} ward)" if ward else f"{place['lat']:.2f}, {place['lon']:.2f}"
        accounts.set_new_to_heat(user, d["new_to_heat"])
        accounts.record_consent(user, self.clock())
        session.add(user)
        self._set(conv, "")
        return [
            Reply(
                f"You are signed up for {user.area_label}. Alerts come each morning from 6:00. "
                "Send /today to see today now.\n\n" + HELP
            )
        ]

    # ---------------------------------------------------------- settings

    def _settings_menu(self, conv: ConversationRow, user: User) -> list[Reply]:
        self._set(conv, "settings")
        return [
            Reply(
                render_settings(user, self._today_for(user)) + "\n\nWhat do you want to change?",
                [
                    [Button("set:place", "Place"), Button("set:work", "Work type")],
                    [Button("set:hours", "Hours"), Button("set:new", "New to heat")],
                    [Button("set:alerts", "Which alerts"), Button("set:done", "Nothing")],
                ],
            )
        ]

    def _settings_choice(self, conv: ConversationRow, user: User, msg: Incoming) -> list[Reply]:
        choice = (msg.button or "").removeprefix("set:")
        if choice == "place":
            self._set(conv, "settings_place", flow="settings")
            return [_place_reply()]
        if choice == "work":
            self._set(conv, "settings_work", flow="settings")
            return [Reply(_work_question(), _work_buttons())]
        if choice == "hours":
            self._set(conv, "settings_hours", flow="settings")
            return [_hours_reply()]
        if choice == "new":
            self._set(conv, "settings_new", flow="settings")
            return [_new_reply()]
        if choice == "alerts":
            self._set(conv, "alerts")
            return [self._alerts_reply(user)]
        self._set(conv, "")
        return [Reply("OK, nothing changed.")]

    def _alerts_reply(self, user: User) -> Reply:
        def mark(on: bool) -> str:
            return "on" if on else "off"

        return Reply(
            "Tap an alert to switch it on or off.",
            [
                [Button("alert:morning", f"Morning: {mark(user.morning_alerts)}")],
                [Button("alert:peak", f"Peak heat reminder: {mark(user.peak_reminders)}")],
                [Button("alert:warm_night", f"Warm night: {mark(user.warm_night_alerts)}")],
                [Button("alert:done", "Done")],
            ],
        )

    def _alerts_choice(self, conv: ConversationRow, user: User, msg: Incoming) -> list[Reply]:
        choice = (msg.button or "").removeprefix("alert:")
        field_for = {"morning": "morning_alerts", "peak": "peak_reminders", "warm_night": "warm_night_alerts"}
        if choice in field_for:
            name = field_for[choice]
            setattr(user, name, not getattr(user, name))
            return [self._alerts_reply(user)]
        self._set(conv, "")
        return [Reply("Saved.\n\n" + render_settings(user, self._today_for(user)))]

    # -------------------------------------------------------------- /plan

    def _plan_answer(self, conv: ConversationRow, user: User, msg: Incoming) -> list[Reply]:
        raw = (msg.button or "").removeprefix("plan:") or (msg.text or "").strip().lower().removesuffix("h").strip()
        if not raw.isdigit() or not 1 <= int(raw) <= PLAN_LATEST - PLAN_EARLIEST:
            return [Reply(f"Please send a number of hours from 1 to {PLAN_LATEST - PLAN_EARLIEST}.")]
        hours = int(raw)
        self._set(conv, "")
        try:
            fc, _, rows, _ = self._forecast(user)
        except ForecastError:
            return [Reply(FORECAST_DOWN)]
        now = self.clock().astimezone(ZoneInfo(fc.tz))
        day = now.date() if now.hour < 18 else now.date() + timedelta(days=1)
        rows = [r for r in rows if datetime.fromisoformat(r["time"]) + timedelta(hours=1) > now]
        windows = plan_windows(rows, day, hours, PLAN_EARLIEST, PLAN_LATEST)
        return [Reply(render_plan(windows, hours, day))]

    # ------------------------------------------------------------ /unwell

    def _unwell_question(self, conv: ConversationRow, i: int) -> list[Reply]:
        self._set(conv, f"unwell:{i}")
        step = SYMPTOM_FLOW[i]
        signs = "\n".join(f"- {s}" for s in step["signs"])
        return [
            Reply(
                f"{step['question']}\n{signs}\n\n{EMERGENCY}",
                [[Button("unwell:yes", "Yes"), Button("unwell:no", "No")]],
            )
        ]

    def _unwell_answer(self, conv: ConversationRow, i: int, msg: Incoming) -> list[Reply]:
        answer = msg.button or (msg.text or "").strip().lower()
        if answer in ("unwell:yes", "yes", "y"):
            self._set(conv, "")
            r = SYMPTOM_FLOW[i]["result"]
            steps = "\n".join(f"{n}. {s}" for n, s in enumerate(r["steps"], start=1))
            return [Reply(f"{r['title']}\n\n{steps}\n\n{EMERGENCY}\n{DISCLAIMER}")]
        if answer in ("unwell:no", "no", "n"):
            if i + 1 < len(SYMPTOM_FLOW):
                return self._unwell_question(conv, i + 1)
            self._set(conv, "")
            steps = "\n".join(f"{n}. {s}" for n, s in enumerate(NO_SIGNS_STEPS, start=1))
            return [Reply(f"No warning signs right now.\n\n{steps}\n\nSend /now for this hour's work and rest times.\n{EMERGENCY}")]
        return self._unwell_question(conv, i)

    # -------------------------------------------------------------- /stop

    def _stop_answer(self, session: Session, conv: ConversationRow, user: User | None, msg: Incoming) -> list[Reply]:
        if msg.button == "stop:yes" or (msg.text or "").strip().lower() == "yes":
            session.delete(conv)
            session.flush()
            if user is not None:
                accounts.delete_account(session, user)
            return [Reply("Done. Your account and all your alerts are deleted. Send /start any time to sign up again.")]
        self._set(conv, "")
        return [Reply("OK, nothing was deleted.")]
