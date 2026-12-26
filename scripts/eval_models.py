"""Model evaluation harness. Real spend only with --max-usd; tests use --dry-run."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SYNTHETIC_PROFILES = [
    {"id": f"synth-{i}", "birth_year": 2000 + i, "tags": ["startups"]} for i in range(7)
]


def json_validity(rows: list[str]) -> float:
    ok = 0
    for raw in rows:
        try:
            json.loads(raw)
            ok += 1
        except json.JSONDecodeError:
            pass
    return ok / len(rows) if rows else 0.0


def agreement(a: list, b: list) -> float:
    if not a:
        return 0.0
    return sum(x == y for x, y in zip(a, b, strict=False)) / len(a)


def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def recommend(metrics: dict) -> dict:
    extract = (
        "haiku"
        if metrics.get("is_opportunity_agreement", 0) >= 0.95
        and metrics.get("age_exact", 0) >= 0.92
        and metrics.get("deadline_exact", 0) >= 0.90
        and metrics.get("json_validity", 0) >= 0.99
        else "sonnet"
    )
    rank = "haiku" if metrics.get("rank_overlap", 0) >= 0.85 else "sonnet"
    return {"extract": extract, "rank": rank}


def _dry_metrics() -> dict:
    haiku = ['[{"i":1,"op":true,"age_min":16,"age_max":25}]', "not-json"]
    sonnet = ['[{"i":1,"op":true,"age_min":16,"age_max":25}]', '[{"i":1,"op":false}]']
    return {
        "json_validity": json_validity(haiku[:1] + sonnet),
        "is_opportunity_agreement": agreement([1, 0], [1, 0]),
        "age_exact": 1.0,
        "deadline_exact": 1.0,
        "rank_overlap": jaccard({1, 2, 3}, {1, 2, 3}),
        "source": "synthetic dry-run fixtures",
        "profiles": 1 + len(SYNTHETIC_PROFILES),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-usd", type=float, default=3.00)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--batch", action="store_true")
    args = parser.parse_args(argv)
    if args.max_usd <= 0:
        print("max-usd must be positive")
        return 2
    if not args.dry_run:
        print("Real eval is human gate H3. Re-run with --dry-run unless you are the owner.")
        print("When running for real: python -m scripts.eval_models --max-usd 3")
        return 2
    metrics = _dry_metrics()
    rec = recommend(metrics)
    report = ROOT / "docs" / "EVAL_REPORT.md"
    report.write_text(
        "# Eval report (dry-run)\n\n"
        f"max_usd={args.max_usd}\n"
        f"source={metrics['source']}\n"
        f"json_validity={metrics['json_validity']}\n"
        f"is_opportunity_agreement={metrics['is_opportunity_agreement']}\n"
        f"age_exact={metrics['age_exact']}\n"
        f"deadline_exact={metrics['deadline_exact']}\n"
        f"rank_overlap={metrics['rank_overlap']}\n\n"
        f"recommendation: {rec}\n\n"
        "Disagreement list is empty in dry-run. Real disagreements are filled after H3.\n",
        encoding="utf-8",
    )
    print(f"wrote {report}")
    print(f"spend_usd=0.00 cap={args.max_usd}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
