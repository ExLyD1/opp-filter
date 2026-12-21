import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_runbook_references_exist():
    runbook = ROOT / "docs" / "RUNBOOK.md"
    if not runbook.exists():
        return
    text = runbook.read_text(encoding="utf-8")
    for match in re.findall(r"`make ([a-z0-9-]+)`", text):
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        assert f"{match}:" in makefile or match in makefile
    for match in re.findall(r"`python -m ([a-z0-9_.]+)`", text):
        rel = Path(*match.split("."))
        assert (ROOT / f"{rel}.py").exists() or (ROOT / rel / "__main__.py").exists()
