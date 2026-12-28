"""Create the Oppfilter Metabase collection, questions, and Overview dashboard.

Idempotent. Prints no secrets. Uses only the standard library.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUERIES = ROOT / "analytics" / "queries"


class MetabaseClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.session_id: str | None = None

    def request(self, method: str, path: str, payload: dict | None = None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.session_id:
            headers["X-Metabase-Session"] = self.session_id
        req = urllib.request.Request(
            self.base_url + path, data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            exc.read()
            raise RuntimeError(f"metabase {method} {path} failed: {exc.code}") from None


def _env(name: str) -> str:
    value = os.environ.get(name) or ""
    if not value:
        raise SystemExit(f"{name} is required")
    return value


def _query_files() -> list[Path]:
    return sorted(QUERIES.glob("*.sql"))


def bootstrap(client: MetabaseClient | None = None) -> None:
    mb_url = _env("MB_URL")
    email = _env("MB_ADMIN_EMAIL")
    password = _env("MB_ADMIN_PASSWORD")
    ro_password = _env("METABASE_RO_PASSWORD")
    pg_host = _env("PG_HOST")
    pg_port = int(os.environ.get("PG_PORT") or "5432")
    pg_db = _env("PG_DB")

    client = client or MetabaseClient(mb_url)
    props = client.request("GET", "/api/session/properties")
    setup_token = props.get("setup-token")
    if setup_token:
        client.request(
            "POST",
            "/api/setup",
            {
                "token": setup_token,
                "user": {
                    "email": email,
                    "password": password,
                    "first_name": "Oppfilter",
                    "last_name": "Admin",
                },
                "prefs": {"site_name": "Oppfilter", "allow_tracking": False},
            },
        )

    session = client.request(
        "POST", "/api/session", {"username": email, "password": password}
    )
    client.session_id = session.get("id")

    databases = client.request("GET", "/api/database")
    db_list = databases.get("data", databases if isinstance(databases, list) else [])
    db_id = None
    for item in db_list:
        if item.get("name") == "Oppfilter":
            db_id = item.get("id")
            break
    if db_id is None:
        created = client.request(
            "POST",
            "/api/database",
            {
                "engine": "postgres",
                "name": "Oppfilter",
                "details": {
                    "host": pg_host,
                    "port": pg_port,
                    "dbname": pg_db,
                    "user": "metabase_ro",
                    "password": ro_password,
                    "ssl": False,
                },
            },
        )
        db_id = created.get("id")

    collections = client.request("GET", "/api/collection")
    collection_id = None
    for item in collections if isinstance(collections, list) else []:
        if item.get("name") == "Oppfilter":
            collection_id = item.get("id")
            break
    if collection_id is None:
        created = client.request(
            "POST", "/api/collection", {"name": "Oppfilter", "color": "#509EE3"}
        )
        collection_id = created.get("id")

    existing_cards = client.request("GET", "/api/card")
    cards_by_name = {
        item.get("name"): item
        for item in (existing_cards if isinstance(existing_cards, list) else [])
    }
    card_ids = []
    for path in _query_files():
        sql = path.read_text(encoding="utf-8")
        name = path.stem
        if name in cards_by_name:
            card_ids.append(cards_by_name[name]["id"])
            continue
        created = client.request(
            "POST",
            "/api/card",
            {
                "name": name,
                "display": "table",
                "collection_id": collection_id,
                "dataset_query": {
                    "type": "native",
                    "native": {"query": sql},
                    "database": db_id,
                },
                "visualization_settings": {},
            },
        )
        card_ids.append(created.get("id"))

    dashboards = client.request("GET", "/api/dashboard")
    dashboard_id = None
    for item in dashboards if isinstance(dashboards, list) else []:
        if item.get("name") == "Overview":
            dashboard_id = item.get("id")
            break
    if dashboard_id is None:
        created = client.request(
            "POST",
            "/api/dashboard",
            {"name": "Overview", "collection_id": collection_id},
        )
        dashboard_id = created.get("id")

    dashboard = client.request("GET", f"/api/dashboard/{dashboard_id}")
    existing = {
        card.get("card_id") or (card.get("card") or {}).get("id")
        for card in dashboard.get("dashcards") or dashboard.get("ordered_cards") or []
    }
    for index, card_id in enumerate(card_ids):
        if card_id in existing:
            continue
        client.request(
            "POST",
            f"/api/dashboard/{dashboard_id}/cards",
            {
                "cardId": card_id,
                "row": index * 4,
                "col": 0,
                "size_x": 12,
                "size_y": 4,
            },
        )
    print("metabase bootstrap complete")


def main() -> None:
    bootstrap()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        print("metabase bootstrap failed", file=sys.stderr)
        raise SystemExit(1) from None
