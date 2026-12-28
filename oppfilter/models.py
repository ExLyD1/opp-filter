"""
SQLAlchemy models.

Deliberately generic: Channel / Post / PostAnalysis carry no
opportunity-specific column names. A second vertical (jobs, real estate,
whatever) needs a new taxonomy row and a new extraction prompt -- not a
migration.

The cost architecture is visible in the shape of these tables:

    PostAnalysis is 1:1 with Post, NOT with (Post, User).

That is the whole trick. Extraction is paid once per post no matter how many
users subscribe to the channel; everything per-user downstream is either free
SQL (Match, via the matcher) or one small call over already-extracted
summaries (the ranker).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import NamedTuple

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# users.subscription_status
TRIAL = "trial"
ACTIVE = "active"
EXPIRED = "expired"
FREE = "free"

# The digest slots a user can toggle: local hour -> (emoji, Ukrainian label).
# A fixed set rather than a free hour picker -- three labelled choices fit on
# screen and need no explaining, where twelve numbered buttons do.
DIGEST_SLOTS: dict[int, tuple[str, str]] = {
    8: ("🌅", "Ранок"),
    14: ("☀️", "День"),
    20: ("🌙", "Вечір"),
}
DEFAULT_DIGEST_HOURS = (8, 20)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    username: Mapped[str | None] = mapped_column(String(64), index=True)
    display_name: Mapped[str | None] = mapped_column(String(128))
    lang: Mapped[str] = mapped_column(String(8), default="uk")
    tz: Mapped[str] = mapped_column(String(64), default="Europe/Kyiv")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    onboarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    subscription_status: Mapped[str] = mapped_column(String(16), default=TRIAL)
    pause_reason: Mapped[str | None] = mapped_column(String(16))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_digest_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    renewal_canceled: Mapped[bool] = mapped_column(Boolean, default=False)
    paywall_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Paid through. Denormalised from the latest payment so entitlement is a
    # column comparison rather than a per-user query -- entitled_users() runs
    # this over the whole table on every digest pass.
    subscription_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Local hours at which a digest may be sent. Three slots by default --
    # morning, midday, evening. Each firing only costs a ranker call when
    # there is actually something new to rank, so an empty slot is free.
    digest_hours: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), default=lambda: list(DEFAULT_DIGEST_HOURS)
    )
    quiet_from: Mapped[int | None] = mapped_column(Integer)
    quiet_to: Mapped[int | None] = mapped_column(Integer)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    bot_blocked: Mapped[bool] = mapped_column(Boolean, default=False)

    # Cooldown for the on-demand "analyse the last N days" button, so it
    # cannot be spammed into a ranker-call bill.
    last_backfill_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    profile: Mapped[UserProfile | None] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )

    def is_entitled(self, now: datetime) -> bool:
        """Whether this user should cost us any AI money right now.

        Spec 6.1: onboarded, profile with interest tags, not paused, then
        free > active > trial. Callers must load `profile` first; an unloaded
        relationship fails closed rather than issuing a lazy query.
        """
        if self.onboarded_at is None:
            return False
        if self.paused:
            return False
        profile = self.__dict__.get("profile")
        tags = getattr(profile, "interest_tags", None) if profile is not None else None
        if not tags:
            return False
        if self.subscription_status == FREE:
            return True
        if self.subscription_status == ACTIVE:
            return self.subscription_until is not None and self.subscription_until > now
        if self.subscription_status == TRIAL:
            return self.trial_ends_at is not None and self.trial_ends_at > now
        return False


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )

    # birth_year is load-bearing: the age filter is a hard requirement, and a
    # user without it is excluded from every post that states an age range.
    # birth_date is the exact form, collected when the user gives one; both
    # are kept because existing rows only have the year -- see age_range_on.
    birth_year: Mapped[int | None] = mapped_column(Integer)
    birth_date: Mapped[date | None] = mapped_column(Date)
    gender: Mapped[str | None] = mapped_column(String(16))
    city: Mapped[str | None] = mapped_column(String(128))
    country: Mapped[str | None] = mapped_column(String(64))
    citizenship: Mapped[str | None] = mapped_column(String(64))
    education_level: Mapped[str | None] = mapped_column(String(64))
    languages: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)

    # "online" | "offline" | "any"
    format_preference: Mapped[str] = mapped_column(String(16), default="any")

    # Validated against the active taxonomy. This is the join key that makes
    # matching free -- see matcher.py.
    interest_tags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)

    # The substance a CV carries
    # Tags say what field someone is in; these say how far along they are and
    # what they have actually done. Two people can share every tag and deserve
    # completely different opportunities -- a first-year with no projects and a
    # founder with a funded startup both tag as "startups". Everything here is
    # extracted once at onboarding and reused by the ranker on every digest.
    career_stage: Mapped[str | None] = mapped_column(String(64))
    current_role: Mapped[str | None] = mapped_column(String(160))
    skills: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    experience: Mapped[str | None] = mapped_column(Text)
    achievements: Mapped[str | None] = mapped_column(Text)
    goals: Mapped[str | None] = mapped_column(Text)
    constraints: Mapped[str | None] = mapped_column(Text)

    # What the user typed, and the full narrative distilled from it plus any
    # CV. Fed to the ranker for the nuance tags cannot express.
    raw_bio: Mapped[str | None] = mapped_column(Text)
    cv_summary: Mapped[str | None] = mapped_column(Text)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped[User] = relationship(back_populates="profile")

    def age_range_on(self, today: date) -> tuple[int, int] | None:
        """
        (min, max) plausible age on `today`, or None when nothing is known.

        Exact -- min == max -- when birth_date is known. With only a birth
        year, the day and month are unknown, so age is genuinely ambiguous by
        one year: someone born in December reads a year older for eleven
        months of it. The age gate must hold for the whole range to fail
        closed rather than let that ambiguity through.
        """
        if self.birth_date is not None:
            years = today.year - self.birth_date.year
            if (today.month, today.day) < (self.birth_date.month, self.birth_date.day):
                years -= 1
            return years, years
        if self.birth_year is None:
            return None
        max_age = today.year - self.birth_year
        return max_age - 1, max_age


class Taxonomy(Base):
    """
    The fixed tag vocabulary both sides of the match must speak.

    Versioned because changing it invalidates every existing
    PostAnalysis.topic_tags -- it is a migration, not a config tweak.
    """

    __tablename__ = "taxonomies"

    id: Mapped[int] = mapped_column(primary_key=True)
    vertical: Mapped[str] = mapped_column(String(64), default="opportunities")
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    tags: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (UniqueConstraint("vertical", "version"),)


# channels.monitoring_method
MTPROTO = "mtproto"  # read via the dedicated monitoring account
BOT_ADMIN = "bot_admin"  # bot was added as admin by the channel owner

# channels.status
PENDING_JOIN = "pending_join"  # queued, waiting on the join rate limiter
PENDING_RESOLVE = "pending_resolve"  # a user gave a handle; not yet verified
MONITORED = "monitored"
FAILED = "failed"  # unresolvable, private, or banned

# user_channels.status -- unsubscribing deletes the row rather than
# transitioning it, so this is the only value ever stored.
SUBSCRIBED = "active"


class Channel(Base):
    __tablename__ = "channels"

    id: Mapped[int] = mapped_column(primary_key=True)
    tg_handle: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    tg_channel_id: Mapped[int | None] = mapped_column(BigInteger)
    title: Mapped[str | None] = mapped_column(String(256))

    is_shared_pack: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    added_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )

    monitoring_method: Mapped[str] = mapped_column(String(16), default=MTPROTO)
    status: Mapped[str] = mapped_column(String(16), default=PENDING_JOIN)

    # Which monitoring account reads this channel. Exists from day one so a
    # second account can be added without a migration when the ~500
    # channels/account ceiling gets close, or when one gets banned.
    account_id: Mapped[int] = mapped_column(Integer, default=1)

    last_seen_message_id: Mapped[int] = mapped_column(BigInteger, default=0)
    last_collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Set when Telegram hands us a FloodWait; the collector skips the channel
    # until it passes rather than retry-looping into a ban.
    backoff_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class UserChannel(Base):
    """Which channels a given user's digest draws from."""

    __tablename__ = "user_channels"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(16), default=SUBSCRIBED)

    __table_args__ = (UniqueConstraint("user_id", "channel_id"),)


class Post(Base):
    __tablename__ = "posts"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"))
    tg_message_id: Mapped[int] = mapped_column(BigInteger)
    raw_text: Mapped[str] = mapped_column(Text)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        # The dedup guarantee. Re-running the collector over the same window
        # is a no-op rather than a duplicate charge.
        UniqueConstraint("channel_id", "tg_message_id"),
        Index("ix_posts_posted_at", "posted_at"),
    )

    analysis: Mapped[PostAnalysis | None] = relationship(
        back_populates="post", uselist=False, cascade="all, delete-orphan"
    )


class PostAnalysis(Base):
    """
    Extraction output. One row per post, shared by every user.

    Persisted rather than recomputed so that "analyse the last N days" costs
    one ranker call instead of re-extracting history.
    """

    __tablename__ = "post_analyses"

    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(
        ForeignKey("posts.id", ondelete="CASCADE"), unique=True
    )

    is_opportunity: Mapped[bool] = mapped_column(Boolean, default=False)

    # Everything below is NULL for is_opportunity = false: rejects are emitted
    # terse (~15 output tokens instead of ~250), which is where a third of the
    # extraction bill goes missing.
    kind: Mapped[str | None] = mapped_column(String(64))
    title: Mapped[str | None] = mapped_column(String(256))
    starts_at: Mapped[date | None] = mapped_column(Date)
    deadline: Mapped[date | None] = mapped_column(Date)
    format: Mapped[str | None] = mapped_column(String(16))  # online/offline/hybrid
    location: Mapped[str | None] = mapped_column(String(128))

    age_min: Mapped[int | None] = mapped_column(Integer)
    age_max: Mapped[int | None] = mapped_column(Integer)
    eligibility_notes: Mapped[str | None] = mapped_column(Text)

    topic_tags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    description_uk: Mapped[str | None] = mapped_column(Text)
    description_en: Mapped[str | None] = mapped_column(Text)
    apply_url: Mapped[str | None] = mapped_column(Text)

    taxonomy_version: Mapped[int] = mapped_column(Integer, default=1)
    model: Mapped[str] = mapped_column(String(64))
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    post: Mapped[Post] = relationship(back_populates="analysis")

    __table_args__ = (
        # The matcher's hot path: opportunities, in tag order, not expired.
        Index("ix_analyses_matching", "is_opportunity", "deadline"),
        Index("ix_analyses_tags", "topic_tags", postgresql_using="gin"),
    )


class Candidate(NamedTuple):
    """A shortlisted post, threaded through matcher -> ranker -> notifier."""

    post: Post
    analysis: PostAnalysis
    channel: Channel


class ExtractionBatch(Base):
    """
    An in-flight Message Batches submission.

    Batch turnaround is asynchronous (up to 24h) and will routinely outlive a
    worker restart, so the mapping from custom_id back to post ids has to
    survive in the database rather than in memory. Results also come back in
    arbitrary order, which is exactly why this mapping is keyed by custom_id
    and never by position.
    """

    __tablename__ = "extraction_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    anthropic_batch_id: Mapped[str] = mapped_column(String(128), unique=True)
    status: Mapped[str] = mapped_column(String(32), default="in_progress")

    # {custom_id: [post_id, ...]} -- one entry per chunk of posts submitted.
    chunks: Mapped[dict] = mapped_column(JSONB)

    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Match(Base):
    __tablename__ = "matches"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"))

    matched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rank_reason: Mapped[str | None] = mapped_column(Text)

    # 1 = thumbs up, -1 = thumbs down. Collected from MVP, used from V2.
    feedback: Mapped[int | None] = mapped_column(Integer)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # No user is ever notified twice about the same post -- including
        # across on-demand backfills, which re-run the same matcher.
        UniqueConstraint("user_id", "post_id"),
    )


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    telegram_user_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    plan: Mapped[str] = mapped_column(String(32))
    is_recurring: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stars: Mapped[int] = mapped_column(Integer)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # Idempotency key for renewals: Telegram re-sends successful_payment on
    # every recurring charge, and we must not extend a period twice.
    telegram_payment_charge_id: Mapped[str] = mapped_column(String(256), unique=True)
    is_refunded: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AiUsage(Base):
    """
    Per-day, per-stage spend. Written on every Claude call from day one --
    the plan's cost model is a hypothesis until this table confirms it.
    """

    __tablename__ = "ai_usage"

    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    stage: Mapped[str] = mapped_column(String(32))  # extract | rank | profile
    model: Mapped[str] = mapped_column(String(64))

    calls: Mapped[int] = mapped_column(Integer, default=0)
    items: Mapped[int] = mapped_column(Integer, default=0)  # posts or users
    tokens_in: Mapped[int] = mapped_column(BigInteger, default=0)
    tokens_out: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    # Writing a new cache entry, billed separately from tokens_in at a 25%
    # premium. Omitting it from usd made spend look lower than it was and let
    # the daily budget under-trigger.
    cache_creation_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    usd: Mapped[float] = mapped_column(Numeric(10, 6), default=0)

    __table_args__ = (UniqueConstraint("day", "stage", "model"),)


class ChannelJoinLog(Base):
    """
    Every join the monitoring account performs, so the rate limiter can prove
    it stayed under the cap. Join rate is the strongest ban signal there is.
    """

    __tablename__ = "channel_join_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(Integer, default=1)
    channel_id: Mapped[int | None] = mapped_column(
        ForeignKey("channels.id", ondelete="SET NULL")
    )
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text)


class AccessGrant(Base):
    __tablename__ = "access_grants"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str | None] = mapped_column(String(64))
    telegram_id: Mapped[int | None] = mapped_column(BigInteger)
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index(
            "uq_access_grants_username_active",
            "username",
            unique=True,
            postgresql_where="revoked_at IS NULL AND username IS NOT NULL",
        ),
        Index(
            "uq_access_grants_telegram_id_active",
            "telegram_id",
            unique=True,
            postgresql_where="revoked_at IS NULL AND telegram_id IS NOT NULL",
        ),
    )


class Checkin(Base):
    __tablename__ = "checkins"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    round: Mapped[int] = mapped_column(Integer)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answer: Mapped[str | None] = mapped_column(String(8))
    outcome: Mapped[str | None] = mapped_column(String(32))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index(
            "uq_checkins_one_open",
            "user_id",
            unique=True,
            postgresql_where="resolved_at IS NULL",
        ),
    )


class UserEvent(Base):
    __tablename__ = "user_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    telegram_id: Mapped[int] = mapped_column(BigInteger, index=True)
    event: Mapped[str] = mapped_column(String(48))
    props: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    __table_args__ = (
        Index("ix_user_events_event_created", "event", "created_at"),
        Index("ix_user_events_user_created", "user_id", "created_at"),
    )


class FeedbackMessage(Base):
    """A user note sent from the feedback menu to the admins."""

    __tablename__ = "feedback_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    category: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reply_text: Mapped[str | None] = mapped_column(Text)


class FeedbackForm(Base):
    __tablename__ = "feedback_forms"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    rating: Mapped[int | None] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FsmState(Base):
    __tablename__ = "fsm_state"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    state: Mapped[str | None] = mapped_column(String(128))
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeat"

    job: Mapped[str] = mapped_column(String(32), primary_key=True)
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class WorkerState(Base):
    """Tiny key/value store for collector cool-downs and health flags."""

    __tablename__ = "worker_state"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
