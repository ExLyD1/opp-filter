from pathlib import Path

from scripts.check_env import check, main


def test_check_env_pass_fail():
    rows = check({"DATABASE_URL": "x", "BOT_TOKEN": "x"}, worker=False)
    as_dict = dict(rows)
    assert as_dict["DATABASE_URL"] is True
    assert as_dict["ANTHROPIC_API_KEY"] is False


def test_example_mode():
    code = main(["--example", str(Path(".env.example"))])
    assert code == 0
