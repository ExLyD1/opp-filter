from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_dockerfile_defaults_to_bot_and_copies_channel_pack():
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY channels_pack.txt ." in text
    assert 'CMD ["python", "-m", "oppfilter.bot"]' in text
    assert 'CMD ["python", "-m", "oppfilter.worker"]' not in text


def test_compose_and_railway_state_start_commands():
    compose = (ROOT / "docker-compose.prod-like.yml").read_text(encoding="utf-8")
    assert "python -m oppfilter.bot" in compose
    assert "python -m oppfilter.worker" in compose
    railway = (ROOT / "railway.toml").read_text(encoding="utf-8")
    assert "python -m oppfilter.bot" in railway
    assert "python -m oppfilter.worker" in railway
    runbook = (ROOT / "docs" / "RUNBOOK.md").read_text(encoding="utf-8")
    assert "python -m oppfilter.bot" in runbook
    assert "python -m oppfilter.worker" in runbook
