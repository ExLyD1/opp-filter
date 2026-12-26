"""Offline session tools never print secrets."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from telethon.crypto import AuthKey
from telethon.sessions import SQLiteSession

from scripts.session_tools import import_package, to_string

SYNTH_HASH = "synthetic_api_hash_do_not_print"
SYNTH_PHONE = "380001112233"
SYNTH_AUTH = "aa" * 32
SYNTH_TWOFA = "synthetic-2fa-secret"


def _write_session(path: Path) -> None:
    session = SQLiteSession(str(path.with_suffix("")))
    session.set_dc(5, "149.154.167.91", 443)
    session.auth_key = AuthKey(data=bytes(range(256)))
    session.save()
    session.close()


def _package(tmp: Path) -> Path:
    folder = tmp / "pkg"
    folder.mkdir()
    meta = {
        "api_id": 2040,
        "api_hash": SYNTH_HASH,
        "phone": SYNTH_PHONE,
        "device_model": "MS-7D70",
        "system_version": "Windows 7",
        "app_version": "6.3.6 x64",
        "lang_code": "ar",
        "dc": 5,
        "two_fa": SYNTH_TWOFA,
        "auth_key": SYNTH_AUTH,
    }
    (folder / "9199.json").write_text(json.dumps(meta), encoding="utf-8")
    _write_session(folder / "9199.session")
    return folder


def test_import_package_prints_no_secrets(tmp_path, capsys, monkeypatch):
    folder = _package(tmp_path)
    monkeypatch.chdir(tmp_path)
    # Point ROOT at tmp so outputs land in the temp tree, not the repo.
    import scripts.session_tools as tools

    monkeypatch.setattr(tools, "ROOT", tmp_path)
    sessions = tmp_path / "sessions"
    import_package(folder, sessions_dir=sessions)
    out = capsys.readouterr().out
    for secret in (SYNTH_HASH, SYNTH_PHONE, SYNTH_AUTH, SYNTH_TWOFA):
        assert secret not in out
    assert "api_id: 2040" in out
    assert "device_model: MS-7D70" in out
    assert (sessions / "monitor.session").exists()
    env_text = (tmp_path / ".env.monitor").read_text(encoding="utf-8")
    assert "TG_API_ID=2040" in env_text
    # The env file holds secrets for the owner to copy; stdout must not.
    assert SYNTH_HASH in env_text


def test_make_client_accepts_string_session(monkeypatch):
    from telethon.crypto import AuthKey
    from telethon.sessions import SQLiteSession, StringSession

    from oppfilter.collector import make_client
    from oppfilter.config import get_settings

    sqlite = SQLiteSession(":memory:")
    sqlite.set_dc(5, "149.154.167.91", 443)
    sqlite.auth_key = AuthKey(data=bytes(range(256)))
    value = StringSession.save(sqlite)
    monkeypatch.setenv("TG_SESSION_STRING", value)
    monkeypatch.setenv("TG_API_ID", "2040")
    monkeypatch.setenv("TG_API_HASH", "testhash")
    get_settings.cache_clear()
    client = make_client()
    assert client is not None
    get_settings.cache_clear()
    monkeypatch.delenv("TG_SESSION_STRING", raising=False)


def test_to_string_writes_file_and_prints_nothing_sensitive(tmp_path, capsys, monkeypatch):
    import scripts.session_tools as tools

    monkeypatch.setattr(tools, "ROOT", tmp_path)
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    _write_session(sessions / "monitor.session")
    to_string(
        session_file=sessions / "monitor.session", out_file=tmp_path / ".session-string"
    )
    out = capsys.readouterr().out
    written = (tmp_path / ".session-string").read_text(encoding="utf-8").strip()
    assert written
    assert written not in out
    assert "wrote .session-string" in out
    # sqlite still readable
    conn = sqlite3.connect(sessions / "monitor.session")
    conn.close()
