"""
Filter: calls the Anthropic API to judge whether channel messages describe
opportunities you are ELIGIBLE for AND actually interested in, based on
profile.MY_PROFILE.

Judges two independent things per message: (1) eligibility (age, gender,
location/citizenship/residency, education level, language requirements,
relocation-timing conflicts) and (2) interest match (entrepreneurship/
business/leadership/tech vs. volunteering/camps/speaking-clubs/etc, which
get filtered out). Both are needed for a message to reach you -- see
main.py's FORWARD_VERDICTS / interest_match check.

Messages are sent to Claude in BATCHES (several messages per API call)
rather than one call per message. This cuts API request count (and
therefore cost/time, since most of the per-call overhead is the fixed
system prompt) roughly by a factor of BATCH_SIZE, with no loss of judgment
quality since each message is still evaluated independently within the
batch.
"""

import json
import re
from datetime import date

from anthropic import Anthropic

from profile import MY_PROFILE

# Haiku 4.5 is ~3-6x cheaper than Sonnet ($1/$5 per MTok in/out vs $3/$15) and
# is plenty capable for this task -- it's a straightforward classification
# against a clearly stated profile, not open-ended reasoning. Switch back to
# "claude-sonnet-4-6" if you notice Haiku making obviously wrong calls.
MODEL = "claude-haiku-4-5-20251001"

# How many messages to bundle into a single Claude API call. Higher = fewer
# calls = lower cost/faster, but a larger blast radius if one call fails
# (the whole batch falls back to "unclear") and a bigger single response for
# the model to get right. 25 works well for short Telegram posts.
BATCH_SIZE = 25

VALID_VERDICTS = {"eligible", "not_eligible", "unclear", "not_opportunity", "expired"}
VALID_INTEREST_LEVELS = {"high", "medium", "low"}

SYSTEM_PROMPT_TEMPLATE = """You are an eligibility AND interest screener. You will be shown \
several numbered messages from Telegram channels that post youth opportunities (jobs, \
scholarships, competitions, programs, events), and a personal profile. Your job is to \
judge, for EACH message independently, (1) whether it is still open/available as of \
today, (2) whether the person described in the profile is ELIGIBLE to apply, (3) whether \
it matches their INTEREST FILTER (see profile -- this actually filters out irrelevant \
categories, it is not just a cosmetic tag), and (4) a short summary in Ukrainian plus a \
few structured fields to help scan the result quickly.

Keep ELIGIBILITY and INTEREST MATCH as two separate, independent judgments -- do not let \
one influence the other. An opportunity can be eligible but low-interest (gets filtered \
out), or high-interest but not eligible (still gets filtered out, just for a different \
reason). Do NOT judge quality or legitimacy. Judge each message on its own -- do not let \
one message's content influence another's verdict.

Today's date is {today}. Check timing FIRST, before eligibility:
- If the message describes a single-occurrence event, webinar, deadline, or application \
window with a stated or clearly implied date/date-range that is entirely in the past \
relative to today, use verdict "expired" -- regardless of whether the person would \
otherwise have been eligible. This includes phrasing like "tomorrow", "this Friday", \
or a specific past date, when the message's own post date makes it clear the event date \
has already passed.
- If a message is a recurring/rolling/ongoing program with no fixed end date, or the \
deadline/date is today or in the future, or no date is mentioned at all, do NOT use \
"expired" -- proceed to normal eligibility judging.
- If it's genuinely ambiguous whether the date has passed, do not guess "expired" -- \
treat it as still open and proceed to eligibility judging (better a false positive on \
timing than wrongly discarding a live opportunity).

If a message is not actually an opportunity (e.g. it's a meme, ad for something \
unrelated, discussion, news, podcast announcement, or a digest/roundup listing multiple \
events rather than describing one specific one), use verdict "not_opportunity".

If, after confirming it's still open, eligibility requirements are not stated clearly \
enough to determine, use verdict "unclear" -- it is better to forward a false positive \
than to silently drop a real opportunity.

Also use today's date to reason about the profile's timing notes (relocation date, \
offline-event conflicts after relocation, interest tagging).

PROFILE:
{profile}

You will receive exactly {count} numbered messages (1 to {count}). Respond with STRICT \
JSON only -- no markdown fences, no extra text -- as a JSON array with EXACTLY {count} \
objects, one per message, in the same order. Each object must have exactly these fields:

- "verdict": one of "eligible", "not_eligible", "unclear", "not_opportunity", "expired".
- "reason": one short sentence in ENGLISH explaining the verdict (for the log file only,
  keep it terse).
- "summary_uk": a short HEADLINE in UKRAINIAN of what the opportunity actually IS, in
  plain everyday language, max ~12 words (e.g. "Онлайн-стажування бізнес-асистента" or
  "Хакатон для стартапів у Львові"). Leave this "" for "not_opportunity" verdicts.
- "description_uk": a slightly longer description in UKRAINIAN, 2-3 short sentences
  (roughly 30-50 words), plain everyday language, covering: what it actually is, who
  it's for / what they're looking for, and what you get out of it (skills, money,
  connections, a certificate, etc. -- whatever is actually stated). Do not just repeat
  the headline in different words -- add real substance from the message. Leave this ""
  for "not_opportunity" verdicts.
- "age_range": the stated or clearly implied age requirement as a short string (e.g.
  "16-25", "18+", "14-17"), or "" if no age requirement is stated.
- "dates": the key date(s) as a short string in DD.MM or DD.MM-DD.MM format (event date
  or application deadline, whichever is more relevant), or "" if no date is stated.
- "format_location": very short string for HOW/WHERE: "онлайн", a city/region name, or
  "онлайн + офлайн" if hybrid. Use "" if genuinely not stated.
- "interest_match": one of "high", "medium", "low" per the INTEREST FILTER in the
  profile above. This is independent of the eligibility verdict -- always fill it in
  regardless of verdict (except leave it "medium" for "not_opportunity"). Downstream,
  "low" means the opportunity gets filtered out entirely, so only use "low" when
  you're confident it matches one of the explicitly NOT WANTED categories -- default
  to "medium" when unsure.

Example shape:
[{{"verdict": "eligible", "reason": "Open to 16-25, remote, no citizenship restriction.", "summary_uk": "Онлайн-стажування бізнес-асистента", "description_uk": "Стажування для тих, хто хоче спробувати себе в адмініструванні бізнес-процесів. Потрібна відповідальність і базова англійська, досвід не обов'язковий. Дає реальний досвід роботи та можливий сертифікат.", "age_range": "16-25", "dates": "01.09", "format_location": "онлайн", "interest_match": "high"}}, ...]
"""

_FALLBACK_ARRAY_RE = re.compile(r"\[.*\]", re.DOTALL)


def _fallback_verdict(reason: str) -> dict:
    """Safe default when a verdict can't be determined/parsed."""
    return {
        "verdict": "unclear",
        "reason": reason,
        "summary_uk": "",
        "description_uk": "",
        "age_range": "",
        "dates": "",
        "format_location": "",
        "interest_match": "medium",
    }


def _clean_str(value, max_len: int = 200) -> str:
    """Coerce a possibly-missing/wrong-type field into a trimmed string."""
    if value is None:
        return ""
    return str(value).strip()[:max_len]


def _normalize_item(item) -> dict:
    """Validate/normalize a single verdict object from the model's array."""
    if not isinstance(item, dict):
        return _fallback_verdict(f"Malformed item in batch response: {item!r}")

    verdict = item.get("verdict")
    if verdict not in VALID_VERDICTS:
        return _fallback_verdict(f"Unexpected verdict value: {verdict!r}")

    interest_match = item.get("interest_match")
    if interest_match not in VALID_INTEREST_LEVELS:
        interest_match = "medium"

    return {
        "verdict": verdict,
        "reason": _clean_str(item.get("reason", ""), 500),
        "summary_uk": _clean_str(item.get("summary_uk", ""), 150),
        "description_uk": _clean_str(item.get("description_uk", ""), 400),
        "age_range": _clean_str(item.get("age_range", ""), 30),
        "dates": _clean_str(item.get("dates", ""), 30),
        "format_location": _clean_str(item.get("format_location", ""), 50),
        "interest_match": interest_match,
    }


def _parse_batch_verdicts(raw_text: str, expected_count: int) -> list:
    """
    Parse the model's response into a list of {"verdict", "reason"} dicts of
    length expected_count. Falls back to "unclear" for the whole batch (or
    for individual malformed items) rather than raising, so one bad response
    can't kill the run -- it just means those messages get forwarded for you
    to check manually instead of being silently dropped.
    """
    text = raw_text.strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = _FALLBACK_ARRAY_RE.search(text)
        if not match:
            reason = f"Could not parse batch response: {text[:200]!r}"
            return [_fallback_verdict(reason) for _ in range(expected_count)]
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            reason = f"Could not parse batch response: {text[:200]!r}"
            return [_fallback_verdict(reason) for _ in range(expected_count)]

    if not isinstance(data, list):
        reason = f"Batch response was not a JSON array: {text[:200]!r}"
        return [_fallback_verdict(reason) for _ in range(expected_count)]

    results = [_normalize_item(item) for item in data]

    # If the model returned the wrong number of items, pad or truncate so
    # callers can always zip() results 1:1 with the input messages. Padding
    # uses "unclear" so nothing gets silently dropped.
    if len(results) < expected_count:
        missing = expected_count - len(results)
        results.extend(
            _fallback_verdict("Model returned fewer verdicts than messages sent.")
            for _ in range(missing)
        )
    elif len(results) > expected_count:
        results = results[:expected_count]

    return results


def judge_eligibility_batch(client: Anthropic, message_texts: list) -> list:
    """
    Calls Claude once to judge eligibility for a batch of message texts.
    Returns a list of {"verdict": ..., "reason": ...} dicts, same length and
    order as message_texts. Never raises for API/parse errors -- returns
    safe "unclear" fallbacks for the whole batch instead, so one failed
    batch can't kill the whole run.
    """
    if not message_texts:
        return []

    count = len(message_texts)
    system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
        today=date.today().isoformat(),
        profile=MY_PROFILE,
        count=count,
    )

    numbered = "\n\n".join(
        f"MESSAGE {i}:\n{text}" for i, text in enumerate(message_texts, start=1)
    )

    try:
        response = client.messages.create(
            model=MODEL,
            # More fields per item now (verdict, reason, summary_uk,
            # description_uk, age_range, dates, format_location,
            # interest_match) -- description_uk is the biggest one (~50
            # words), so budget more tokens per message than before.
            max_tokens=420 * count + 200,
            system=system_prompt,
            messages=[{"role": "user", "content": numbered}],
        )
    except Exception as e:  # noqa: BLE001 - deliberately broad, caller logs and continues
        reason = f"API call failed: {e}"
        return [_fallback_verdict(reason) for _ in range(count)]

    raw_text = "".join(
        block.text for block in response.content if getattr(block, "type", None) == "text"
    )
    return _parse_batch_verdicts(raw_text, count)


def chunk(items: list, size: int) -> list:
    """Splits a list into consecutive chunks of at most `size` items each."""
    return [items[i : i + size] for i in range(0, len(items), size)]
