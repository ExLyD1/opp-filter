"""
Shared Anthropic client, spend accounting, and defensive JSON parsing.

The parsing helpers here are lifted almost unchanged from the prototype's
filter.py, which had this exactly right: a malformed model response must never
kill a run. A batch that fails to parse degrades to per-item fallbacks and the
pipeline moves on.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date

from anthropic import AsyncAnthropic
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from oppfilter.clock import now
from oppfilter.config import get_settings
from oppfilter.models import AiUsage
from oppfilter.pricing import estimate_usd

log = logging.getLogger(__name__)
_settings = get_settings()
_client: AsyncAnthropic | None = None
_budget_bot = None


def set_budget_bot(bot) -> None:
    global _budget_bot
    _budget_bot = bot


async def _notify_budget_once() -> None:
    if _budget_bot is None:
        return
    from datetime import timedelta

    from oppfilter.notify_admin import notify_admins

    spent = 0.0
    try:
        from oppfilter.db import session_scope

        async with session_scope() as session:
            spent = await spent_today(session)
    except Exception:
        log.exception("budget notify spend lookup failed")
    await notify_admins(
        _budget_bot,
        f"Daily AI budget reached (${spent:.2f} / ${get_settings().daily_usd_budget:.2f}). Pipeline paused.",
        dedup_key=f"budget:{now().date().isoformat()}",
        min_interval=timedelta(days=1),
    )


def get_client() -> AsyncAnthropic:
    global _client
    if _client is None:
        _client = AsyncAnthropic(api_key=_settings.anthropic_api_key)
    return _client


class _ClientProxy:
    def __getattr__(self, name: str):
        return getattr(get_client(), name)


client = _ClientProxy()

_ARRAY_RE = re.compile(r"\[.*\]", re.DOTALL)
_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


def _salvage_objects(text: str) -> list:
    """
    Scan out every complete top-level {...} object in `text`.

    A response cut off by max_tokens has no closing bracket, so strict JSON
    parsing throws away a whole chunk over its last, half-written item. Walking
    brace depth recovers the items that did finish -- turning "lose 25 posts"
    into "lose the one that was truncated".

    String-aware, so a brace inside a description cannot throw off the depth
    count.
    """
    objects: list = []
    depth = 0
    start = -1
    in_string = False
    escaped = False

    for i, ch in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                try:
                    parsed = json.loads(text[start : i + 1])
                except json.JSONDecodeError:
                    pass
                else:
                    if isinstance(parsed, dict):
                        objects.append(parsed)
                start = -1
            elif depth < 0:
                depth = 0  # stray brace; resynchronise

    return objects


def parse_json_array(raw_text: str) -> list | None:
    """
    Pull a JSON array out of a model response.

    Tolerates markdown fences, surrounding prose, and responses truncated by
    max_tokens. Returns None only when nothing at all can be recovered --
    callers then fall back per item rather than raising.
    """
    text = raw_text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        pass
    else:
        if isinstance(data, list):
            return data

    match = _ARRAY_RE.search(text)
    if match:
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            pass
        else:
            if isinstance(data, list):
                return data

    # Last resort: the response was cut off mid-array. Keep what completed.
    salvaged = _salvage_objects(text)
    if salvaged:
        log.warning("recovered %d item(s) from a truncated response", len(salvaged))
        return salvaged
    return None


def parse_json_object(raw_text: str) -> dict | None:
    """
    Pull a JSON object out of a model response.

    Same tolerance as parse_json_array (fences, prose around it), but no
    truncation salvage -- a cut-off single object has no completed sibling to
    recover, so returning None and letting the caller fall back is correct.
    """
    text = raw_text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        pass
    else:
        if isinstance(data, dict):
            return data

    match = _OBJECT_RE.search(text)
    if match:
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
        if isinstance(data, dict):
            return data
    return None


def index_by_i(data: list, n: int) -> dict[int, dict]:
    """
    Map a parsed JSON array back onto n numbered items by each entry's "i".

    Trusts the model's own index rather than list position: it is the field
    that ties a result to its input, and it survives the model dropping or
    reordering an entry.
    """
    by_index: dict[int, dict] = {}
    for entry in data:
        if not isinstance(entry, dict):
            continue
        idx = clean_int(entry.get("i"), 1, n)
        if idx is not None:
            by_index.setdefault(idx, entry)
    return by_index


def text_of(response) -> str:
    """Concatenate the text blocks of a Message response."""
    return "".join(
        block.text for block in response.content if getattr(block, "type", None) == "text"
    )


def clean_str(value: object, max_len: int) -> str | None:
    """Coerce a possibly-missing/wrong-type field into a trimmed string."""
    if value is None:
        return None
    text = str(value).strip()[:max_len]
    return text or None


def clean_int(value: object, lo: int, hi: int) -> int | None:
    """Coerce to an int inside [lo, hi], else None."""
    try:
        n = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return n if lo <= n <= hi else None


def clean_date(value: object) -> date | None:
    """Parse an ISO date. The prompts ask for ISO precisely so this can stay dumb."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


async def record_usage(
    session: AsyncSession,
    stage: str,
    usage,
    *,
    calls: int = 1,
    items: int = 0,
    model: str | None = None,
    batch: bool = False,
) -> None:
    """
    Accumulate one call's tokens into today's ai_usage row.

    Called on every single Claude request. The plan's cost model is a
    hypothesis until this table confirms it against real traffic.
    """
    model = model or _settings.model
    tokens_in = getattr(usage, "input_tokens", 0) or 0
    tokens_out = getattr(usage, "output_tokens", 0) or 0
    cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
    cache_creation = getattr(usage, "cache_creation_input_tokens", 0) or 0
    usd = estimate_usd(
        model, tokens_in, tokens_out, cache_read, cache_creation, batch=batch
    )

    stmt = pg_insert(AiUsage).values(
        day=now().date(),
        stage=stage,
        model=model,
        calls=calls,
        items=items,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        cache_read_tokens=cache_read,
        cache_creation_tokens=cache_creation,
        usd=usd,
    )
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=["day", "stage", "model"],
            set_={
                "calls": AiUsage.calls + calls,
                "items": AiUsage.items + items,
                "tokens_in": AiUsage.tokens_in + tokens_in,
                "tokens_out": AiUsage.tokens_out + tokens_out,
                "cache_read_tokens": AiUsage.cache_read_tokens + cache_read,
                "cache_creation_tokens": AiUsage.cache_creation_tokens + cache_creation,
                "usd": AiUsage.usd + usd,
            },
        )
    )

    # Zero cache reads across repeated identical-prefix calls means a silent
    # invalidator crept into the system prompt (a date, a uuid, a reordered
    # dict). Cheap to notice here, annoying to notice on the invoice.
    if cache_read == 0 and tokens_in > 2000:
        log.debug("stage=%s no cache read on a %d-token prompt", stage, tokens_in)


async def spent_today(session: AsyncSession) -> float:
    """Total USD recorded across all stages today."""
    total = await session.scalar(
        select(func.sum(AiUsage.usd)).where(AiUsage.day == now().date())
    )
    return float(total or 0)


async def budget_available(session: AsyncSession) -> bool:
    """
    Whether we may spend more today.

    A runaway channel, a re-added pack, or a bad backfill loop should cost a
    capped amount, not an empty account.
    """
    spent = await spent_today(session)
    budget = get_settings().daily_usd_budget
    if spent >= budget:
        log.warning(
            "daily AI budget reached: $%.4f >= $%.2f -- pausing new work",
            spent,
            budget,
        )
        return False
    return True


async def complete(
    session: AsyncSession,
    *,
    stage: str,
    system: str,
    content,
    max_tokens: int,
    items: int = 1,
):
    """
    One budgeted, cached, accounted-for Claude call.

    Every caller wants the same shape -- a cached system prompt, usage
    recorded on success, the daily budget checked first -- and none of it
    should be re-decided per call site. Returns None on a budget stop or any
    API failure; callers keep their own fallback (skip, keep-all, empty dict).
    """
    if not await budget_available(session):
        await _notify_budget_once()
        return None
    try:
        response = await get_client().messages.create(
            model=_settings.stage_model(stage),
            max_tokens=max_tokens,
            system=[
                {
                    "type": "text",
                    "text": system,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            messages=[{"role": "user", "content": content}],
        )
    except Exception:
        log.exception("stage=%s Claude call failed", stage)
        return None

    await record_usage(session, stage, response.usage, items=items)
    return response
