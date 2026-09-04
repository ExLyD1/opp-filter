"""
Ranking: one small Claude call per user per digest.

This is the only per-user AI cost in the system, and it is deliberately tiny:
the prompt carries the user's profile plus the *already-extracted summaries*
of at most `shortlist_size` posts -- never the raw post text, which the
extractor has already read once on everyone's behalf.

Its job is the nuance a tag intersection cannot express: "moving to Austria in
September, so in-person events in Kyiv after that are useless", "camps only if
they are startup-focused". The prototype proved that judgement is worth having;
this keeps it while paying for it once per user per day instead of once per
user per post.

Budget: ~1,900 input + ~150 output tokens => about $0.0027/user/day.
"""

from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from oppfilter import llm
from oppfilter.config import get_settings
from oppfilter.models import Channel, Post, PostAnalysis, UserProfile
from oppfilter.taxonomy import label

log = logging.getLogger(__name__)
_settings = get_settings()

SYSTEM_PROMPT = """You are a personal curator for a youth opportunities service.

You are given one person's profile and a small numbered shortlist of opportunities \
that have ALREADY passed hard filtering for age eligibility, topic overlap, format, \
and deadline. Your job is the judgement those filters cannot make: does this specific \
person actually want to see this?

Drop an item only when you have a concrete reason from the profile -- a stated \
disinterest, a location or timing conflict, a language or education requirement they \
do not meet, or a topic they explicitly said they do not want. Do NOT drop something \
merely because it seems ordinary. When genuinely unsure, KEEP it: a mildly irrelevant \
card costs one glance, a wrongly dropped one costs a real opportunity.

For every item you keep, write one short sentence in UKRAINIAN saying why it suits \
this person specifically -- referencing something real from their profile, not generic \
praise. Maximum 15 words.

Respond with STRICT JSON only -- no markdown fences, no commentary -- a single array \
with one object per shortlisted item, in the order given:
[{"i": 1, "keep": true, "why": "..."}, {"i": 2, "keep": false, "why": ""}]"""


def profile_block(profile: UserProfile) -> str:
    """
    The user's profile as the ranker sees it.

    Everything extracted at onboarding goes in. This costs perhaps 700 extra
    input tokens per call -- a fraction of a cent per user per month -- and it
    is what lets the ranker tell a first-year apart from a founder when both
    carry the same tags. Detail here is the cheapest quality we can buy.
    """
    bits: list[str] = []
    if profile.birth_year:
        bits.append(f"Рік народження: {profile.birth_year}")
    if profile.gender:
        bits.append(f"Стать: {profile.gender}")
    if profile.city or profile.country:
        bits.append(
            "Локація: " + ", ".join(x for x in (profile.city, profile.country) if x)
        )
    if profile.citizenship:
        bits.append(f"Громадянство: {profile.citizenship}")
    if profile.education_level:
        bits.append(f"Освіта: {profile.education_level}")
    if profile.career_stage:
        bits.append(f"Етап карʼєри: {profile.career_stage}")
    if profile.current_role:
        bits.append(f"Зараз: {profile.current_role}")
    if profile.languages:
        bits.append("Мови: " + ", ".join(profile.languages))
    if profile.skills:
        bits.append("Навички: " + ", ".join(profile.skills))
    if profile.format_preference != "any":
        bits.append(f"Формат: {profile.format_preference}")
    if profile.interest_tags:
        bits.append("Інтереси: " + ", ".join(label(t) for t in profile.interest_tags))
    if profile.experience:
        bits.append(f"Досвід: {profile.experience}")
    if profile.achievements:
        bits.append(f"Досягнення: {profile.achievements}")
    if profile.goals:
        bits.append(f"Цілі: {profile.goals}")

    # Constraints decide eligibility that tags cannot express -- relocation
    # dates, visa limits, "no camps unless technical". Last and uncompressed,
    # because it is the most likely reason to drop something.
    if profile.constraints:
        bits.append(f"Обмеження та плани: {profile.constraints}")

    free_text = profile.cv_summary or profile.raw_bio
    if free_text:
        bits.append(f"Про себе: {free_text}")

    return "\n".join(bits)


def _candidate_block(rows: list[tuple[Post, PostAnalysis, Channel]]) -> str:
    """Shortlisted items, as summaries. Raw post text never appears here."""
    out = []
    for n, (_post, analysis, _channel) in enumerate(rows, start=1):
        fields = [f"{n}. {analysis.title or '(без назви)'}"]
        if analysis.kind:
            fields.append(f"тип: {analysis.kind}")
        if analysis.age_min or analysis.age_max:
            fields.append(f"вік: {analysis.age_min or '?'}-{analysis.age_max or '?'}")
        if analysis.format:
            fields.append(f"формат: {analysis.format}")
        if analysis.location:
            fields.append(f"місце: {analysis.location}")
        if analysis.deadline:
            fields.append(f"дедлайн: {analysis.deadline.isoformat()}")
        if analysis.eligibility_notes:
            fields.append(f"вимоги: {analysis.eligibility_notes}")
        if analysis.description_uk:
            fields.append(analysis.description_uk)
        out.append("\n   ".join(fields))
    return "\n\n".join(out)


async def rank(
    session: AsyncSession,
    profile: UserProfile,
    rows: list[tuple[Post, PostAnalysis, Channel]],
) -> list[tuple[tuple[Post, PostAnalysis, Channel], str | None]]:
    """
    Filter and annotate a shortlist.

    Returns the kept rows paired with their one-line reason. On any failure --
    API error, unparseable response -- everything is kept unannotated. Failing
    open is right here: the hard filters already ran, so the worst case is a
    slightly noisier digest, not an ineligible one.
    """
    if not rows:
        return []

    user_content = (
        f"PROFILE:\n{profile_block(profile)}\n\n"
        f"SHORTLIST ({len(rows)} items):\n{_candidate_block(rows)}"
    )

    try:
        response = await llm.client.messages.create(
            model=_settings.model,
            max_tokens=80 * len(rows) + 200,
            system=[
                {
                    "type": "text",
                    "text": SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            messages=[{"role": "user", "content": user_content}],
        )
    except Exception:
        log.exception("ranker call failed -- keeping the whole shortlist")
        return [(row, None) for row in rows]

    await llm.record_usage(session, "rank", response.usage, items=1)

    data = llm.parse_json_array(llm.text_of(response))
    if data is None:
        log.warning("unparseable ranker response -- keeping the whole shortlist")
        return [(row, None) for row in rows]

    verdicts: dict[int, dict] = {}
    for entry in data:
        if isinstance(entry, dict):
            idx = llm.clean_int(entry.get("i"), 1, len(rows))
            if idx is not None:
                verdicts.setdefault(idx, entry)

    kept = []
    for n, row in enumerate(rows, start=1):
        verdict = verdicts.get(n)
        # An item the model said nothing about is kept, per fail-open.
        if verdict is None or verdict.get("keep", True):
            kept.append((row, llm.clean_str(verdict.get("why") if verdict else None, 200)))

    log.info("ranker kept %d/%d", len(kept), len(rows))
    return kept
