"""Analytics views, read-only role, saved queries, and Metabase bootstrap."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import ClassVar
from urllib.parse import urlparse

import asyncpg
import pytest

from oppfilter.analytics_views import VIEW_NAMES, VIEW_STATEMENTS
from scripts.create_readonly_role import create_readonly_role
from scripts.metabase_bootstrap import MetabaseClient, bootstrap
from tests.conftest import TEST_DB_URL

ROOT = Path(__file__).resolve().parent.parent
QUERIES = ROOT / "analytics" / "queries"
QUERY_FILES = [
    "funnel_by_step.sql",
    "dropoff_after_error.sql",
    "errors_by_code_week.sql",
    "retention_by_signup_week.sql",
    "days_since_last_active.sql",
    "trial_to_paid.sql",
    "cost_vs_revenue_per_user.sql",
    "blocked_bot_rate.sql",
    "channel_health.sql",
    "feedback_by_category.sql",
]


def _dsn(url: str = TEST_DB_URL) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def _apply_views(conn) -> None:
    for statement in VIEW_STATEMENTS:
        await conn.execute(statement)


async def test_views_hide_private_columns(session):
    conn = await asyncpg.connect(_dsn())
    try:
        await _apply_views(conn)
        for view in VIEW_NAMES:
            cols = {
                row["column_name"]
                for row in await conn.fetch(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = 'analytics' AND table_name = $1
                    """,
                    view,
                )
            }
            forbidden = {
                "username",
                "telegram_id",
                "raw_bio",
                "cv_summary",
                "text",
                "reply_text",
                "display_name",
            }
            assert cols.isdisjoint(forbidden), (view, cols)
        users_cols = {
            row["column_name"]
            for row in await conn.fetch(
                """
                SELECT column_name FROM information_schema.columns
                WHERE table_schema = 'analytics' AND table_name = 'users_safe'
                """
            )
        }
        assert "user_hash" in users_cols
        assert "language" in users_cols
    finally:
        await conn.close()


async def test_saved_queries_run_on_seeded_db(session):
    from oppfilter.models import Channel, FeedbackMessage, User, UserEvent

    user = User(telegram_id=9601, lang="uk", username="hidden")
    session.add(user)
    await session.flush()
    session.add(UserEvent(user_id=user.id, telegram_id=9601, event="start", props={}))
    session.add(
        UserEvent(user_id=user.id, telegram_id=9601, event="profile_failed", props={})
    )
    session.add(Channel(tg_handle="demochan", status="monitored"))
    session.add(FeedbackMessage(user_id=user.id, category="idea", text="secret note"))
    await session.commit()

    conn = await asyncpg.connect(_dsn())
    try:
        await _apply_views(conn)
        for name in QUERY_FILES:
            sql = (QUERIES / name).read_text(encoding="utf-8")
            assert sql.lstrip().startswith("--")
            rows = await conn.fetch(sql)
            assert rows is not None
            blob = " ".join(str(dict(row)) for row in rows)
            assert "secret note" not in blob
            assert "hidden" not in blob
            assert "9601" not in blob
    finally:
        await conn.close()


async def test_readonly_role_can_read_views_only(session, monkeypatch):
    conn = await asyncpg.connect(_dsn())
    try:
        await _apply_views(conn)
    finally:
        await conn.close()

    password = "metabase-ro-test-pass"
    await create_readonly_role(TEST_DB_URL, password)
    await create_readonly_role(TEST_DB_URL, password)

    parsed = urlparse(_dsn())
    ro = await asyncpg.connect(
        host=parsed.hostname,
        port=parsed.port or 5432,
        user="metabase_ro",
        password=password,
        database=parsed.path.lstrip("/"),
    )
    try:
        await ro.fetch("SELECT user_hash FROM analytics.users_safe")
        await ro.fetch("SELECT name FROM analytics.events")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await ro.fetch("SELECT id FROM users")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await ro.fetch("SELECT id FROM user_profiles")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await ro.fetch("SELECT id FROM feedback_messages")
    finally:
        await ro.close()


class _FakeMetabase(BaseHTTPRequestHandler):
    store: ClassVar[dict] = {}

    def log_message(self, format, *args):
        return

    def _read(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def _send(self, payload, code=200):
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        path = urlparse(self.path).path
        store = self.store
        if path == "/api/session/properties":
            token = None if store.get("setup_done") else "setup-token"
            self._send({"setup-token": token})
            return
        if path == "/api/database":
            self._send({"data": store.setdefault("databases", [])})
            return
        if path == "/api/collection":
            self._send(store.setdefault("collections", []))
            return
        if path == "/api/card":
            self._send(store.setdefault("cards", []))
            return
        if path == "/api/dashboard":
            self._send(store.setdefault("dashboards", []))
            return
        if path.startswith("/api/dashboard/"):
            dash_id = int(path.rsplit("/", 1)[-1])
            dash = next(d for d in store["dashboards"] if d["id"] == dash_id)
            self._send(dash)
            return
        self._send({"error": "missing"}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        body = self._read()
        store = self.store
        if path == "/api/setup":
            store["setup_done"] = True
            self._send({"id": 1})
            return
        if path == "/api/session":
            self._send({"id": "session-1"})
            return
        if path == "/api/database":
            item = {"id": 10, "name": body.get("name")}
            store.setdefault("databases", []).append(item)
            self._send(item)
            return
        if path == "/api/collection":
            item = {"id": 20, "name": body.get("name")}
            store.setdefault("collections", []).append(item)
            self._send(item)
            return
        if path == "/api/card":
            item = {"id": 30 + len(store.setdefault("cards", [])), "name": body.get("name")}
            store["cards"].append(item)
            self._send(item)
            return
        if path == "/api/dashboard":
            item = {
                "id": 40,
                "name": body.get("name"),
                "dashcards": [],
            }
            store.setdefault("dashboards", []).append(item)
            self._send(item)
            return
        if path.endswith("/cards"):
            dash = store["dashboards"][0]
            dash.setdefault("dashcards", []).append({"card_id": body.get("cardId")})
            self._send({"id": 1})
            return
        self._send({"error": "missing"}, 404)


def test_metabase_bootstrap_is_idempotent(monkeypatch):
    _FakeMetabase.store = {}
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeMetabase)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        monkeypatch.setenv("MB_URL", f"http://{host}:{port}")
        monkeypatch.setenv("MB_ADMIN_EMAIL", "admin@example.com")
        monkeypatch.setenv("MB_ADMIN_PASSWORD", "admin-pass")
        monkeypatch.setenv("METABASE_RO_PASSWORD", "ro-pass")
        monkeypatch.setenv("PG_HOST", "localhost")
        monkeypatch.setenv("PG_PORT", "5432")
        monkeypatch.setenv("PG_DB", "oppfilter")
        bootstrap(MetabaseClient(f"http://{host}:{port}"))
        first_cards = len(_FakeMetabase.store.get("cards", []))
        bootstrap(MetabaseClient(f"http://{host}:{port}"))
        assert first_cards == 10
        assert len(_FakeMetabase.store.get("cards", [])) == 10
        assert _FakeMetabase.store["collections"][0]["name"] == "Oppfilter"
        assert _FakeMetabase.store["dashboards"][0]["name"] == "Overview"
    finally:
        server.shutdown()
        server.server_close()
