"""A5: rate limits, security headers, body size limit, no stack traces."""

from backend.hardening import LIMITS, MAX_BODY_BYTES, RateLimiter
from tests.test_api import LAT, LON, client, sign_up  # noqa: F401  (fixture)


def from_ip(ip: str) -> dict:
    return {"X-Forwarded-For": ip}


def test_limiter_window_slides():
    now = [0.0]
    rl = RateLimiter({"x": (2, 10)}, clock=lambda: now[0])
    assert rl.hit("x", "a") and rl.hit("x", "a")
    assert not rl.hit("x", "a")
    assert rl.hit("x", "b")  # other callers are not affected
    now[0] = 10.0
    assert rl.hit("x", "a")


def test_sign_up_is_limited_per_ip(client):
    n, _ = LIMITS["signup"]
    body = {"lat": LAT, "lon": LON, "accept_privacy": True}
    for _ in range(n):
        assert client.post("/api/users", json=body, headers=from_ip("203.0.113.5")).status_code == 201
    r = client.post("/api/users", json=body, headers=from_ip("203.0.113.5"))
    assert r.status_code == 429 and "Too many" in r.json()["detail"]
    assert client.post("/api/users", json=body, headers=from_ip("203.0.113.6")).status_code == 201


def test_accounts_per_ip_per_day_are_capped(client):
    state = client.app.state.hs
    state.limiter.limits["signup"] = (1000, 3600)  # isolate the daily cap
    n, _ = LIMITS["signup_day"]
    for _ in range(n):
        assert client.post("/api/users", json={"accept_privacy": True, "lat": LAT, "lon": LON}, headers=from_ip("198.51.100.1")).status_code == 201
    assert client.post("/api/users", json={"accept_privacy": True, "lat": LAT, "lon": LON}, headers=from_ip("198.51.100.1")).status_code == 429


def test_last_forwarded_address_is_the_one_counted(client):
    # A caller cannot dodge the limit by putting fake addresses first; Caddy appends the real one last.
    n, _ = LIMITS["signup"]
    for i in range(n):
        client.post("/api/users", json={"accept_privacy": True, "lat": LAT, "lon": LON}, headers=from_ip(f"10.0.0.{i}, 203.0.113.9"))
    r = client.post("/api/users", json={"accept_privacy": True, "lat": LAT, "lon": LON}, headers=from_ip("10.9.9.9, 203.0.113.9"))
    assert r.status_code == 429


def test_geocode_water_and_preview_are_limited(client):
    state = client.app.state.hs
    for bucket, n in (("geocode", 3), ("water", 2), ("preview", 1)):
        state.limiter.limits[bucket] = (n, 60)
    for _ in range(3):
        assert client.get("/api/geocode", params={"q": "Kurla"}).status_code == 200
    assert client.get("/api/geocode", params={"q": "Kurla"}).status_code == 429
    for _ in range(2):
        assert client.get("/api/water", params={"lat": LAT, "lon": LON}).status_code != 429
    assert client.get("/api/water", params={"lat": LAT, "lon": LON}).status_code == 429
    auth = sign_up(client)
    assert client.post("/api/me/alerts/preview", headers=auth).status_code == 201
    assert client.post("/api/me/alerts/preview", headers=auth).status_code == 429


def test_security_headers_on_api_and_errors(client):
    for r in (client.get("/api/meta"), client.get("/api/me")):
        assert r.headers["X-Content-Type-Options"] == "nosniff"
        assert r.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert r.headers["X-Frame-Options"] == "DENY"
        csp = r.headers["Content-Security-Policy"]
        assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp
        # Only the tile hosts are allowed besides ourselves.
        hosts = {w.rstrip(";") for w in csp.split() if w.startswith("https://")}
        assert hosts == {"https://tiles.openfreemap.org", "https://tile.openstreetmap.org"}


def test_large_bodies_are_refused(client):
    big = "x" * (MAX_BODY_BYTES + 1)
    r = client.post("/api/users", content=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_no_stack_trace_in_responses(settings, store):
    from fastapi.testclient import TestClient

    from backend.main import create_app

    app = create_app(settings, store)

    @app.get("/api/boom")
    def boom():
        raise RuntimeError("secret detail /app/backend/main.py line 1")

    # Put the route ahead of the web app's catch-all, which exists once web/dist is built.
    app.router.routes.insert(0, app.router.routes.pop())

    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/api/boom")
    assert r.status_code == 500
    assert "secret" not in r.text and "Traceback" not in r.text and "main.py" not in r.text


def test_sign_up_needs_privacy_consent_and_stores_its_version(client):
    from sqlalchemy import select

    from backend.accounts import POLICY_VERSION
    from backend.db import User

    r = client.post("/api/users", json={"lat": LAT, "lon": LON})
    assert r.status_code == 422 and "privacy" in r.json()["detail"]
    sign_up(client)
    with client.app.state.hs.sessions() as s:
        user = s.scalar(select(User))
        assert user.policy_version == POLICY_VERSION and user.consent_at is not None
        assert user.last_active_at is not None


def test_admin_page_needs_the_token_and_shows_counts_only(settings, store):
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from backend.main import create_app

    with TestClient(create_app(settings, store)) as c:  # no ADMIN_TOKEN: the page does not exist
        assert c.get("/api/admin/summary").status_code == 404
    with TestClient(create_app(replace(settings, admin_token="s3cret-admin"), store)) as c:
        assert c.get("/api/admin/summary").status_code == 401
        assert c.get("/api/admin/summary", headers={"Authorization": "Bearer wrong"}).status_code == 401
        r = c.post("/api/users", json={"lat": 19.08763, "lon": 72.88671, "accept_privacy": True, "name": "Ravi",
                                       "whatsapp_number": "+919812345678"})
        assert r.status_code == 201
        c.get("/api/forecast", params={"lat": LAT, "lon": LON})
        r = c.get("/api/admin/summary", headers={"Authorization": "Bearer s3cret-admin"})
        assert r.status_code == 200
        body = r.json()
        assert body["users_by_ward"] == {"L": 1}
        assert body["forecast_cells"]["cached"] >= 1
        text = r.text
        for private in ("Ravi", "9812345678", "19.08", "72.88", "s3cret"):
            assert private not in text
