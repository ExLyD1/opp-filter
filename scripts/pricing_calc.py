"""Deterministic Stars price recommendation."""

from __future__ import annotations

import argparse

NICE = [49, 99, 129, 149, 199, 249, 299, 349, 399, 499]


def recommend(
    *,
    extract_per_1000: float,
    posts_per_month: int,
    rank_per_digest: float,
    digests_per_user: int,
    translation_share: float,
    hosting: float,
    paying: int,
    free: int,
    trial: int,
    margin: float,
    net_per_star: float = 0.009,
) -> dict:
    extraction = extract_per_1000 * (posts_per_month / 1000)
    translation = extraction * translation_share
    fixed = extraction + translation + hosting
    variable = rank_per_digest * digests_per_user
    entitled = paying + free + trial
    total = fixed + variable * entitled
    target = total * (1 + margin)
    net_needed = target / paying if paying else target
    stars = net_needed / net_per_star if net_per_star else 0
    nice = next((n for n in NICE if n >= stars), NICE[-1])
    return {
        "fixed": round(fixed, 4),
        "variable": round(variable, 4),
        "total_cost": round(total, 4),
        "stars_raw": round(stars, 2),
        "stars_nice": nice,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--extract-per-1000", type=float, default=0.96)
    parser.add_argument("--posts-per-month", type=int, default=15000)
    parser.add_argument("--rank-per-digest", type=float, default=0.003)
    parser.add_argument("--digests-per-user", type=int, default=60)
    parser.add_argument("--translation-share", type=float, default=0.1)
    parser.add_argument("--hosting-usd", type=float, default=10)
    parser.add_argument("--paying", type=int, default=20)
    parser.add_argument("--free", type=int, default=10)
    parser.add_argument("--trial", type=int, default=15)
    parser.add_argument("--margin", type=float, default=0.4)
    args = parser.parse_args()
    result = recommend(
        extract_per_1000=args.extract_per_1000,
        posts_per_month=args.posts_per_month,
        rank_per_digest=args.rank_per_digest,
        digests_per_user=args.digests_per_user,
        translation_share=args.translation_share,
        hosting=args.hosting_usd,
        paying=args.paying,
        free=args.free,
        trial=args.trial,
        margin=args.margin,
    )
    for k, v in result.items():
        print(f"{k}: {v}")
    print("sensitivity paying x free:")
    for paying in (5, 10, 20, 50):
        for free in (5, 10, 30):
            row = recommend(
                extract_per_1000=args.extract_per_1000,
                posts_per_month=args.posts_per_month,
                rank_per_digest=args.rank_per_digest,
                digests_per_user=args.digests_per_user,
                translation_share=args.translation_share,
                hosting=args.hosting_usd,
                paying=paying,
                free=free,
                trial=args.trial,
                margin=args.margin,
            )
            print(f"  paying={paying} free={free} stars={row['stars_nice']}")
    print("Stars payout lock: 21 days, 1000 Stars minimum.")


if __name__ == "__main__":
    main()
