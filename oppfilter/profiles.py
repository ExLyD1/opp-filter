"""
Profile building: free-text bio (or a CV) -> a structured UserProfile.

This runs ONCE per user, at onboarding, not per post. That is the point: the
prototype re-read a profile paragraph on every single judgement, which is
exactly the cost we are removing. Here the profile is distilled once into
structured fields plus taxonomy tags, and everything downstream compares
against those.

The tags this produces MUST come from the same vocabulary the extractor uses.
That shared vocabulary is the entire reason matching can be free -- see
taxonomy.py.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from oppfilter import llm, taxonomy
from oppfilter.config import get_settings
from oppfilter.models import UserProfile

log = logging.getLogger(__name__)
_settings = get_settings()

SYSTEM_PROMPT = f"""You build a structured profile of a person for a service that \
filters youth opportunities. You are given what they wrote about themselves, their CV \
as a PDF, or both.

Extract only what is actually stated or unmistakably implied. Never invent details. \
When something is not stated, use null -- a guessed field silently distorts every \
future match.

When a CV is attached, read the whole document: education, experience, skills, \
languages, and location. If the person also wrote a message, their message takes \
priority where the two disagree -- it is more current than the CV, and it is where \
they say what they are looking for now.

A CV is dense with signal. Mine it properly: someone's projects, job titles, awards, \
and the seniority those imply decide which opportunities suit them far more than \
their field does. Two people can share every interest and still deserve completely \
different things -- a first-year with no projects and a founder with a funded startup \
both "do startups". Capture what separates them.

Respond with STRICT JSON only -- no markdown fences, no commentary:
{{"birth_year": <int>|null, "gender": "male"|"female"|null, "city": "..."|null, \
"country": "..."|null, "citizenship": "..."|null, "education_level": "..."|null, \
"career_stage": "..."|null, "current_role": "..."|null, "languages": ["..."], \
"skills": ["..."], "experience": "..."|null, "achievements": "..."|null, \
"goals": "..."|null, "constraints": "..."|null, \
"format_preference": "online"|"offline"|"any", "interest_tags": ["..."], \
"summary": "..."}}

Field rules (everything in UKRAINIAN except "skills" and "interest_tags"):
- "birth_year": a four-digit year. If they gave an age instead, convert it using the \
current year, given below. If neither is stated, null -- do not guess.
- "education_level": e.g. "школа", "бакалавр 2 курс", "магістр".
- "career_stage": how far along they are, e.g. "школяр", "студент", "джуніор", \
"мідл", "засновник". Infer it from the CV's actual content -- years of experience, \
seniority of roles, scale of projects -- not from their age.
- "current_role": what they are doing right now, e.g. "учень 11 класу", \
"Frontend-розробник у стартапі", "фрилансер".
- "languages": language names in Ukrainian, with level if stated, e.g. \
"англійська (B2)".
- "skills": concrete technical and professional skills, in their ORIGINAL form \
(Python, React, Figma, SQL, Photoshop). Up to 20. These are proper nouns -- do not \
translate them.
- "experience": 2-4 sentences on what they have actually DONE -- jobs, internships, \
projects they built, volunteering, responsibilities held. Name the specifics: \
companies, project names, technologies, durations. This is the single most useful \
field for judging whether something is beneath them or beyond them.
- "achievements": awards, competitions won or placed in, scholarships held, \
publications, notable numbers (users, revenue, team size). null if genuinely none.
- "goals": what they are looking for next, stated or clearly implied by their \
trajectory -- a first job, a scholarship abroad, a co-founder, practical experience.
- "constraints": anything that rules opportunities in or out -- relocation plans WITH \
DATES, availability, visa or citizenship limits, things they explicitly do not want. \
Keep exact dates; they decide eligibility later.
- "format_preference": "any" unless they clearly want only one.
- "interest_tags": 3-8 slugs from the list below, EXACTLY as written. Pick what they \
would actually want to hear about. Omit tags for things they said they do NOT want. \
Never invent a tag that is not on the list.
- "summary": 3-6 sentences tying it together the way a good mentor would describe \
them to someone else -- who they are, what they can already do, where they are headed, \
and anything unusual worth knowing. Do not repeat the fields above verbatim; add the \
judgement that connects them.

Prefer specifics over generalities everywhere. "Побудував Telegram-бота на Python з \
1000 користувачів" is useful; "має досвід у програмуванні" is not.

TAGS:
{taxonomy.prompt_block()}"""


async def parse_profile(
    session: AsyncSession, text: str, *, pdf_base64: str | None = None
) -> dict:
    """
    Turn free text (and optionally a CV PDF) into profile fields.

    Claude reads PDFs natively as a document content block, so a CV needs no
    parsing library -- just the bytes. Returns {} when nothing usable comes
    back, letting the caller fall back to asking questions directly.
    """
    year = datetime.now(timezone.utc).year
    content: list[dict] = []

    if pdf_base64:
        content.append(
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": pdf_base64,
                },
            }
        )

    content.append(
        {
            "type": "text",
            "text": f"The current year is {year}.\n\nWhat they wrote:\n{text}",
        }
    )

    try:
        response = await llm.client.messages.create(
            model=_settings.model,
            max_tokens=1200,
            system=[
                {
                    "type": "text",
                    "text": SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            messages=[{"role": "user", "content": content}],
        )
    except Exception:
        log.exception("profile parse failed")
        return {}

    await llm.record_usage(session, "profile", response.usage, items=1)

    raw = llm.text_of(response).strip()
    # This prompt returns an object, not an array, so parse_json_array's
    # array-shaped recovery does not apply.
    import json
    import re

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if not match:
            log.warning("unparseable profile response: %r", raw[:300])
            return {}
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return {}

    return data if isinstance(data, dict) else {}


def apply_to_profile(profile: UserProfile, data: dict, raw_text: str) -> None:
    """
    Write parsed fields onto a profile, validating as we go.

    birth_year is bounded to a plausible range: a hallucinated 1900 would
    silently exclude the user from every age-restricted opportunity, which is
    the exact failure the age filter exists to prevent.
    """
    year = datetime.now(timezone.utc).year
    profile.birth_year = llm.clean_int(data.get("birth_year"), year - 80, year - 10)
    profile.gender = (
        data["gender"] if data.get("gender") in ("male", "female") else None
    )
    profile.city = llm.clean_str(data.get("city"), 128)
    profile.country = llm.clean_str(data.get("country"), 64)
    profile.citizenship = llm.clean_str(data.get("citizenship"), 64)
    profile.education_level = llm.clean_str(data.get("education_level"), 64)

    languages = data.get("languages")
    profile.languages = (
        [str(x)[:32] for x in languages if isinstance(x, str)][:8]
        if isinstance(languages, list)
        else []
    )

    profile.format_preference = (
        data["format_preference"]
        if data.get("format_preference") in ("online", "offline", "any")
        else "any"
    )
    profile.interest_tags = taxonomy.validate_tags(data.get("interest_tags"))

    # The CV substance. Generous limits: this is written once per user and read
    # by the ranker, where detail is exactly what makes the judgement good.
    profile.career_stage = llm.clean_str(data.get("career_stage"), 64)
    profile.current_role = llm.clean_str(data.get("current_role"), 160)
    skills = data.get("skills")
    profile.skills = (
        [str(x).strip()[:48] for x in skills if isinstance(x, str) and x.strip()][:20]
        if isinstance(skills, list)
        else []
    )
    profile.experience = llm.clean_str(data.get("experience"), 2000)
    profile.achievements = llm.clean_str(data.get("achievements"), 1200)
    profile.goals = llm.clean_str(data.get("goals"), 800)
    profile.constraints = llm.clean_str(data.get("constraints"), 800)

    profile.cv_summary = llm.clean_str(data.get("summary"), 2000)
    profile.raw_bio = raw_text[:4000]
