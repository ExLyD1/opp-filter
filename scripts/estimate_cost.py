"""
Measure what extraction actually costs, per 1,000 posts.

The plan's cost model is an estimate until this says otherwise. Run it against
real collected posts once the collector has been going:

    docker compose run --rm worker python -m scripts.estimate_cost
    docker compose run --rm worker python -m scripts.estimate_cost --samples

With no posts in the database it falls back to built-in sample posts, which at
least validates that the prompt produces well-formed output and that rejects
really do come back terse.

This makes one real (non-batch) API call per chunk and costs a fraction of a
cent.
"""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

from oppfilter import llm
from oppfilter.config import get_settings
from oppfilter.db import session_scope
from oppfilter.extractor import _parse_chunk, _request_params
from oppfilter.models import Post
from oppfilter.pricing import estimate_usd

_settings = get_settings()

# Realistic shapes: a keeper, an expired event, a non-opportunity, an
# age-restricted programme, and an ad. The mix matters -- the whole cost
# argument rests on rejects being cheap.
SAMPLES = [
    """🚀 Відкрито набір на безкоштовну програму для молодих підприємців!
Startup Bootcamp 2026 — 6 тижнів онлайн-навчання з менторами з IT-компаній.
Ти навчишся валідувати ідею, будувати MVP і питчити інвесторам.
Для учасників 18-25 років. Дедлайн подачі: 15 вересня 2026.
Реєстрація: https://example.com/bootcamp""",
    """Нагадуємо, що вже завтра, 3 березня, відбудеться вебінар
«Як скласти резюме». Початок о 18:00. Реєстрація за посиланням.""",
    """Друзі, ми досягли 10 000 підписників! 🎉
Дякуємо кожному з вас за довіру. Попереду ще багато корисного контенту!""",
    """📢 Стипендійна програма для студентів технічних спеціальностей
Фонд оголошує конкурс на здобуття стипендії 2026/27.
Розмір: 50 000 грн на рік. Вимоги: громадянство України,
студент 2-4 курсу, середній бал не нижче 85.
Подача документів до 30 листопада.""",
    """Купуй курси зі знижкою 70%! Тільки сьогодні!
Промокод SALE70. Переходь за посиланням 👉 https://example.com/sale""",
    """Хакатон AI for Ukraine 🇺🇦
48 годин, команди по 3-5 осіб, призовий фонд 200 000 грн.
Локація: Київ, офлайн. 12-14 грудня 2026.
Вік учасників: від 16 років. Реєстрація відкрита до 1 грудня.""",
]


class _FakePost:
    """Minimal stand-in so samples can go through the real request builder."""

    def __init__(self, i: int, text: str) -> None:
        self.id = i
        self.raw_text = text


async def main() -> None:
    use_samples = "--samples" in sys.argv

    async with session_scope() as session:
        posts: list = []
        if not use_samples:
            posts = list(
                (
                    await session.execute(
                        select(Post)
                        .order_by(Post.posted_at.desc())
                        .limit(_settings.extract_batch_size)
                    )
                ).scalars()
            )

        source = "real posts"
        if not posts:
            posts = [_FakePost(i, t) for i, t in enumerate(SAMPLES)]
            source = "built-in samples"

        print(f"Extracting {len(posts)} {source} with {_settings.model}...\n")

        response = await llm.client.messages.create(**_request_params(posts))
        usage = response.usage
        analyses = _parse_chunk(llm.text_of(response), posts)

    kept = [a for a in analyses if a.is_opportunity]
    tokens_in = usage.input_tokens
    tokens_out = usage.output_tokens
    cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0

    print("--- results ---")
    for analysis in analyses:
        if analysis.is_opportunity:
            age = (
                f"{analysis.age_min or '?'}-{analysis.age_max or '?'}"
                if (analysis.age_min or analysis.age_max)
                else "—"
            )
            print(
                f"  ✅ {analysis.title}\n"
                f"     kind={analysis.kind} age={age} "
                f"deadline={analysis.deadline} fmt={analysis.format}\n"
                f"     tags={analysis.topic_tags}"
            )
        else:
            print("  ⛔ (reject)")

    per_post_in = tokens_in / len(posts)
    per_post_out = tokens_out / len(posts)
    usd = estimate_usd(_settings.model, tokens_in, tokens_out, cache_read)
    per_1000 = usd / len(posts) * 1000

    print("\n--- tokens ---")
    print(f"  input:       {tokens_in:>7} ({per_post_in:.0f}/post)")
    print(f"  output:      {tokens_out:>7} ({per_post_out:.0f}/post)")
    print(f"  cache read:  {cache_read:>7}")
    print(f"  kept:        {len(kept)}/{len(posts)} ({len(kept) / len(posts):.0%})")

    print("\n--- cost ---")
    print(f"  this call:            ${usd:.6f}")
    print(f"  per 1,000 posts:      ${per_1000:.2f}   (plan estimate: $1.23)")
    print(f"  per 1,000, batch API: ${per_1000 / 2:.2f}   (plan estimate: $0.62)")
    print(
        f"  15k posts/month:      ${per_1000 * 15:.2f} standard / "
        f"${per_1000 * 7.5:.2f} batch"
    )

    if per_1000 > 1.6:
        print(
            "\n  ⚠️  Materially above the plan's estimate. Shorten `desc` in the "
            "extraction prompt, or raise EXTRACT_BATCH_SIZE above 25."
        )


if __name__ == "__main__":
    asyncio.run(main())
