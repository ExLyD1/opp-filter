"""
Offline session helpers for the dedicated monitoring account.

None of these subcommands open a network connection. None of them print
api_hash, phone, twoFA, auth_key, or a StringSession value.

    python -m scripts.session_tools import-package ./tdata
    python -m scripts.session_tools to-string
    python -m scripts.session_tools fingerprint-check
    python -m scripts.session_tools convert-tdata ./tdata
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRET_JSON_KEYS = frozenset(
    {"auth_key", "api_hash", "twoFA", "two_fa", "phone", "password", "session"}
)
PUBLIC_JSON_KEYS = (
    "api_id",
    "device_model",
    "system_version",
    "app_version",
    "lang_code",
    "system_lang_code",
    "dc",
)


def _chmod600(path: Path) -> None:
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)


def _find_package_files(folder: Path) -> tuple[Path, Path]:
    json_files = sorted(folder.glob("*.json"))
    session_files = sorted(folder.glob("*.session"))
    if not json_files:
        raise SystemExit("no JSON metadata file found in the package folder")
    if not session_files:
        raise SystemExit("no .session file found in the package folder")
    return json_files[0], session_files[0]


def _load_public_meta(json_path: Path) -> dict:
    data = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit("package JSON is not an object")
    return data


def _write_env_monitor(meta: dict, dest: Path) -> None:
    """Write KEY=value pairs the owner pastes into .env. Never prints values."""
    lines = [
        f"TG_API_ID={meta.get('api_id', '')}",
        f"TG_API_HASH={meta.get('api_hash', '')}",
        f"TG_DEVICE_MODEL={meta.get('device_model', '')}",
        f"TG_SYSTEM_VERSION={meta.get('system_version', '')}",
        f"TG_APP_VERSION={meta.get('app_version', '')}",
        f"TG_LANG_CODE={meta.get('lang_code', '')}",
        f"TG_SYSTEM_LANG_CODE={meta.get('system_lang_code', meta.get('lang_code', ''))}",
    ]
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _chmod600(dest)


def import_package(folder: Path, *, sessions_dir: Path | None = None) -> None:
    json_path, session_path = _find_package_files(folder)
    meta = _load_public_meta(json_path)
    dest_dir = sessions_dir or (ROOT / "sessions")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / "monitor.session"
    shutil.copy2(session_path, dest)
    _chmod600(dest)
    env_path = ROOT / ".env.monitor"
    _write_env_monitor(meta, env_path)

    print(f"wrote session file: {dest}")
    print(f"api_id: {meta.get('api_id')}")
    print(f"device_model: {meta.get('device_model')}")
    print(f"app_version: {meta.get('app_version')}")
    print(f"dc: {meta.get('dc')}")
    print("set these env vars from .env.monitor (values are not printed):")
    print("  TG_API_ID TG_API_HASH TG_DEVICE_MODEL TG_SYSTEM_VERSION")
    print("  TG_APP_VERSION TG_LANG_CODE TG_SYSTEM_LANG_CODE")
    print(f"wrote {env_path.name} (gitignored, mode 600); .env was not edited")


def to_string(*, session_file: Path | None = None, out_file: Path | None = None) -> None:
    from telethon.sessions import SQLiteSession, StringSession

    src = session_file or (ROOT / "sessions" / "monitor.session")
    if not src.exists():
        raise SystemExit("sessions/monitor.session is missing")
    sqlite = SQLiteSession(str(src.with_suffix("")))
    try:
        string = StringSession.save(sqlite)
    finally:
        sqlite.close()
    dest = out_file or (ROOT / ".session-string")
    dest.write_text(string, encoding="utf-8")
    _chmod600(dest)
    print(f"wrote {dest.name} (gitignored, mode 600); value is not printed")


def fingerprint_check(*, json_path: Path | None = None) -> int:
    from oppfilter.config import get_settings

    settings = get_settings()
    if json_path is None:
        candidates = (
            list((ROOT / "tdata").glob("*.json")) if (ROOT / "tdata").exists() else []
        )
        if not candidates:
            print("no package JSON found; skip fingerprint-check")
            return 0
        json_path = candidates[0]
    meta = _load_public_meta(json_path)
    mapping = {
        "device_model": settings.tg_device_model,
        "system_version": settings.tg_system_version,
        "app_version": settings.tg_app_version,
        "lang_code": settings.tg_lang_code,
        "api_id": str(settings.tg_api_id),
    }
    mismatches = []
    for field, expected in mapping.items():
        actual = meta.get(field)
        if actual is None:
            continue
        if str(actual) != str(expected):
            mismatches.append(field)
    if mismatches:
        print("fingerprint mismatches: " + ", ".join(mismatches))
        return 1
    print("fingerprint matches on compared fields")
    return 0


def convert_tdata(folder: Path) -> None:
    try:
        from opentele.api import UseCurrentSession
        from opentele.td import TDesktop
    except ImportError as e:
        raise SystemExit(
            "opentele is not installed. pip install -r requirements-tools.txt"
        ) from e

    tdesk = TDesktop(str(folder / "tdata" if (folder / "tdata").exists() else folder))
    if not tdesk.isLoaded():
        raise SystemExit("could not load tdata")
    dest = ROOT / "sessions" / "monitor.session"
    dest.parent.mkdir(parents=True, exist_ok=True)
    client = tdesk.ToTelethon(session=str(dest.with_suffix("")), flag=UseCurrentSession)
    # ToTelethon returns a client; we only needed the session file written.
    print(f"wrote session file via opentele: {dest}")
    del client


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline monitoring-session tools")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_imp = sub.add_parser("import-package")
    p_imp.add_argument("path")
    sub.add_parser("to-string")
    p_fp = sub.add_parser("fingerprint-check")
    p_fp.add_argument("--json", dest="json_path", default=None)
    p_cv = sub.add_parser("convert-tdata")
    p_cv.add_argument("path")
    args = parser.parse_args(argv)

    if args.cmd == "import-package":
        import_package(Path(args.path))
        return 0
    if args.cmd == "to-string":
        to_string()
        return 0
    if args.cmd == "fingerprint-check":
        return fingerprint_check(json_path=Path(args.json_path) if args.json_path else None)
    if args.cmd == "convert-tdata":
        convert_tdata(Path(args.path))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
