from pathlib import Path

from scripts.seed import load_handles_from_text


def test_text_loader(tmp_path: Path):
    path = tmp_path / "channels_pack.txt"
    path.write_text(
        "# comment\n\n@AlphaChan\nhttps://t.me/BetaChan\nt.me/AlphaChan\nGammaChan\n",
        encoding="utf-8",
    )
    assert load_handles_from_text(path) == ["AlphaChan", "BetaChan", "GammaChan"]
