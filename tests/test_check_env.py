from pathlib import Path

from scripts.check_env import check, main, warnings


def test_check_env_pass_fail():
    rows = check({"DATABASE_URL": "x", "BOT_TOKEN": "x"}, worker=False)
    as_dict = dict(rows)
    assert as_dict["DATABASE_URL"] is True
    assert as_dict["ANTHROPIC_API_KEY"] is False
    assert "TG_API_ID" not in as_dict
    assert "TG_API_HASH" not in as_dict


def test_bot_does_not_require_telegram_api_keys():
    env = {
        "DATABASE_URL": "x",
        "BOT_TOKEN": "x",
        "ANTHROPIC_API_KEY": "x",
        "ADMIN_IDS": "1",
        "MODEL": "claude-haiku-4-5",
    }
    rows = dict(check(env, worker=False))
    assert all(rows.values())
    assert "TG_API_ID" not in rows


def test_worker_requires_api_and_session(tmp_path: Path):
    env = {
        "DATABASE_URL": "x",
        "BOT_TOKEN": "x",
        "ANTHROPIC_API_KEY": "x",
        "ADMIN_IDS": "1",
        "MODEL": "claude-haiku-4-5",
        "TG_API_ID": "1",
        "TG_API_HASH": "hash",
    }
    rows = dict(check(env, worker=True))
    assert rows["TG_API_ID"] is True
    assert rows["TG_API_HASH"] is True
    assert rows["TG_SESSION_STRING_OR_FILE"] is False

    env["TG_SESSION_STRING"] = "session"
    assert dict(check(env, worker=True))["TG_SESSION_STRING_OR_FILE"] is True

    env.pop("TG_SESSION_STRING")
    session_file = tmp_path / "monitor.session"
    session_file.write_text("x", encoding="utf-8")
    env["SESSION_PATH"] = str(tmp_path / "monitor")
    assert dict(check(env, worker=True))["TG_SESSION_STRING_OR_FILE"] is True


def test_session_path_warns_outside_container(monkeypatch):
    monkeypatch.setattr("scripts.check_env._in_container", lambda: False)
    assert warnings({"SESSION_PATH": "/app/sessions/monitor"}, worker=True) == [
        "SESSION_PATH"
    ]
    monkeypatch.setattr("scripts.check_env._in_container", lambda: True)
    assert warnings({"SESSION_PATH": "/app/sessions/monitor"}, worker=True) == []


def test_check_env_never_prints_values(capsys, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://secret-value")
    monkeypatch.setenv("BOT_TOKEN", "123:secret-token")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret")
    monkeypatch.setenv("ADMIN_IDS", "1")
    monkeypatch.setenv("MODEL", "claude-haiku-4-5")
    main([])
    out = capsys.readouterr().out
    assert "secret-value" not in out
    assert "secret-token" not in out
    assert "sk-ant-secret" not in out


def test_example_mode():
    code = main(["--example", str(Path(".env.example"))])
    assert code == 0
