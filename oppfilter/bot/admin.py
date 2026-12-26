"""Admin panel. Included before generic menu routers. Non-admins are ignored."""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    TelegramObject,
)
from sqlalchemy import func, select

from oppfilter.access import grant_free, revoke_free
from oppfilter.admin_stats import collect_stats, funnel_counts, render_funnel, render_stats
from oppfilter.analytics import track
from oppfilter.clock import now
from oppfilter.collector import monitor_connected
from oppfilter.config import get_settings
from oppfilter.db import session_scope
from oppfilter.escaping import escape_html
from oppfilter.i18n import t
from oppfilter.llm import spent_today
from oppfilter.models import (
    ACTIVE,
    EXPIRED,
    FAILED,
    FREE,
    TRIAL,
    AccessGrant,
    Channel,
    FeedbackMessage,
    Match,
    Payment,
    User,
    UserChannel,
    UserProfile,
    WorkerHeartbeat,
)

router = Router()
PAGE = 10


class IsAdmin(BaseFilter):
    async def __call__(self, event: TelegramObject) -> bool:
        user = getattr(event, "from_user", None)
        if user is None:
            return False
        return user.id in get_settings().admin_id_list


router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())


class AdminFSM(StatesGroup):
    grant = State()
    revoke = State()
    delete = State()
    feedback_reply = State()


def admin_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Stats", callback_data="adm:stats"),
                InlineKeyboardButton(text="Users", callback_data="adm:users:0:all"),
            ],
            [
                InlineKeyboardButton(text="Grant free", callback_data="adm:grant"),
                InlineKeyboardButton(text="Revoke free", callback_data="adm:revoke"),
            ],
            [
                InlineKeyboardButton(text="Delete user", callback_data="adm:delete"),
                InlineKeyboardButton(text="System health", callback_data="adm:health"),
            ],
            [
                InlineKeyboardButton(
                    text="Зворотний зв'язок", callback_data="adm:feedback"
                ),
            ],
            [
                InlineKeyboardButton(text="Today", callback_data="adm:stats:today"),
                InlineKeyboardButton(text="7d", callback_data="adm:stats:7d"),
                InlineKeyboardButton(text="30d", callback_data="adm:stats:30d"),
                InlineKeyboardButton(text="All", callback_data="adm:stats:all"),
            ],
        ]
    )


@router.message(Command("admin"))
@router.message(Command("stats"))
async def open_admin(message: Message) -> None:
    await message.answer("Admin panel", reply_markup=admin_kb())


@router.callback_query(F.data == "adm:stats")
@router.callback_query(F.data.startswith("adm:stats:"))
async def stats(callback: CallbackQuery) -> None:
    window = "all"
    if callback.data and callback.data.startswith("adm:stats:"):
        window = callback.data.split(":")[2]
    async with session_scope() as session:
        data = await collect_stats(session, window)
        funnel = await funnel_counts(session)
    await callback.message.answer(render_stats(data) + "\n" + render_funnel(funnel))
    await callback.answer()


def _filter_users(users: list[User], chip: str) -> list[User]:
    current = now()
    if chip == "trial":
        return [u for u in users if u.subscription_status == TRIAL]
    if chip == "free":
        return [u for u in users if u.subscription_status == FREE]
    if chip == "paid":
        return [u for u in users if u.subscription_status == ACTIVE]
    if chip == "paused":
        return [u for u in users if u.paused]
    if chip == "expired":
        return [
            u
            for u in users
            if u.subscription_status == EXPIRED
            or (u.subscription_status == TRIAL and not u.is_entitled(current))
        ]
    if chip == "new":
        return [u for u in users if u.onboarded_at is None]
    return users


def paginate(users: list[User], page: int, size: int = PAGE) -> list[User]:
    return users[page * size : (page + 1) * size]


@router.callback_query(F.data.startswith("adm:users:"))
async def users_page(callback: CallbackQuery) -> None:
    _, _, page_s, chip = callback.data.split(":")
    page = int(page_s)
    async with session_scope() as session:
        from sqlalchemy.orm import selectinload

        users = list(
            (
                await session.execute(
                    select(User)
                    .options(selectinload(User.profile))
                    .order_by(User.created_at.desc())
                )
            ).scalars()
        )
    filtered = _filter_users(users, chip)
    chunk = paginate(filtered, page)
    rows = []
    for u in chunk:
        label = f"@{u.username}" if u.username else str(u.telegram_id)
        onboarded = u.onboarded_at.strftime("%d.%m") if u.onboarded_at else "-"
        seen = u.last_seen_at.strftime("%d.%m") if u.last_seen_at else "-"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{label} · {u.subscription_status} · {onboarded} · {seen}",
                    callback_data=f"adm:user:{u.id}",
                )
            ]
        )
    nav = []
    if page > 0:
        nav.append(
            InlineKeyboardButton(text="Prev", callback_data=f"adm:users:{page - 1}:{chip}")
        )
    if (page + 1) * PAGE < len(filtered):
        nav.append(
            InlineKeyboardButton(text="Next", callback_data=f"adm:users:{page + 1}:{chip}")
        )
    if nav:
        rows.append(nav)
    chips = [
        InlineKeyboardButton(text=name, callback_data=f"adm:users:0:{key}")
        for key, name in (
            ("all", "All"),
            ("trial", "Trial"),
            ("free", "Free"),
            ("paid", "Paid"),
            ("paused", "Paused"),
            ("expired", "Expired"),
            ("new", "Not onboarded"),
        )
    ]
    rows.append(chips[:4])
    rows.append(chips[4:])
    await callback.message.answer(
        f"Users ({len(filtered)})",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=rows
            or [[InlineKeyboardButton(text="None", callback_data="adm:stats")]]
        ),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm:user:"))
async def user_card(callback: CallbackQuery) -> None:
    user_id = int(callback.data.split(":")[2])
    async with session_scope() as session:
        user = await session.get(User, user_id)
        if user is None:
            await callback.answer()
            return
        profile = await session.scalar(
            select(UserProfile).where(UserProfile.user_id == user.id)
        )
        own = await session.scalar(
            select(func.count(UserChannel.id)).where(UserChannel.user_id == user.id)
        )
        cards = await session.scalar(
            select(func.count(Match.id)).where(Match.user_id == user.id)
        )
        up = await session.scalar(
            select(func.count(Match.id)).where(
                Match.user_id == user.id, Match.feedback == 1
            )
        )
        down = await session.scalar(
            select(func.count(Match.id)).where(
                Match.user_id == user.id, Match.feedback == -1
            )
        )
        applied = await session.scalar(
            select(func.count(Match.id)).where(
                Match.user_id == user.id, Match.applied_at.is_not(None)
            )
        )
    tags = ",".join(profile.interest_tags) if profile else ""
    text = (
        f"User {user.telegram_id} @{user.username or '-'}\n"
        f"status={user.subscription_status} lang={user.lang} tz={user.tz}\n"
        f"onboarded={user.onboarded_at} last_seen={user.last_seen_at}\n"
        f"tags={tags} channels={own} cards={cards} last_digest={user.last_digest_at}\n"
        f"feedback up/down/applied={up}/{down}/{applied}"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Grant", callback_data=f"adm:g:{user.id}"),
                InlineKeyboardButton(text="Revoke", callback_data=f"adm:rc:{user.id}"),
            ],
            [
                InlineKeyboardButton(text="Pause/Resume", callback_data=f"adm:p:{user.id}"),
                InlineKeyboardButton(text="Delete", callback_data=f"adm:d:{user.id}"),
            ],
        ]
    )
    await callback.message.answer(text, reply_markup=kb)
    await callback.answer()


def _parse_targets(raw: str) -> list[str]:
    return [p for p in raw.replace(",", " ").replace("\n", " ").split() if p]


@router.callback_query(F.data == "adm:grant")
async def ask_grant(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminFSM.grant)
    await callback.message.answer("Send the @username (or numeric id) of the person")
    await callback.answer()


@router.message(AdminFSM.grant)
async def do_grant(message: Message, state: FSMContext) -> None:
    await state.clear()
    parts = _parse_targets(message.text or "")
    lines = []
    async with session_scope() as session:
        for part in parts:
            result = await grant_free(
                session,
                username=part if not part.lstrip("@").isdigit() else None,
                telegram_id=int(part.lstrip("@")) if part.lstrip("@").isdigit() else None,
                by_admin_id=message.from_user.id,
            )
            lines.append(f"{part}: {result.status}")
            if result.status in {"created", "upgraded_existing"}:
                await track(
                    session,
                    result.user,
                    "grant_created",
                    telegram_id=message.from_user.id,
                )
    await message.answer("\n".join(lines) or "invalid")


@router.message(Command("grant"))
async def grant_cmd(message: Message) -> None:
    bits = (message.text or "").split(maxsplit=2)
    if len(bits) < 2:
        await message.answer("Usage: /grant @name [note]")
        return
    async with session_scope() as session:
        result = await grant_free(
            session,
            username=bits[1],
            by_admin_id=message.from_user.id,
            note=bits[2] if len(bits) > 2 else None,
        )
        await track(session, result.user, "grant_created", telegram_id=message.from_user.id)
    await message.answer(result.status)


@router.callback_query(F.data == "adm:revoke")
async def ask_revoke(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminFSM.revoke)
    await callback.message.answer("Send @username or id to revoke")
    await callback.answer()


@router.message(AdminFSM.revoke)
async def do_revoke(message: Message, state: FSMContext) -> None:
    await state.clear()
    raw = (message.text or "").strip()
    async with session_scope() as session:
        fallback = await revoke_free(
            session,
            username=raw if not raw.isdigit() else None,
            telegram_id=int(raw) if raw.isdigit() else None,
            by_admin_id=message.from_user.id,
        )
        await track(session, None, "grant_revoked", telegram_id=message.from_user.id)
    await message.answer(f"Revoked. Fallback status: {fallback}")


@router.message(Command("revoke"))
async def revoke_cmd(message: Message) -> None:
    bits = (message.text or "").split()
    if len(bits) < 2:
        await message.answer("Usage: /revoke @name")
        return
    async with session_scope() as session:
        fallback = await revoke_free(
            session, username=bits[1], by_admin_id=message.from_user.id
        )
    await message.answer(f"Revoked. Fallback status: {fallback}")


@router.callback_query(F.data.startswith("adm:g:"))
async def grant_id(callback: CallbackQuery) -> None:
    user_id = int(callback.data.split(":")[2])
    async with session_scope() as session:
        user = await session.get(User, user_id)
        if user:
            await grant_free(
                session,
                username=user.username,
                telegram_id=user.telegram_id,
                by_admin_id=callback.from_user.id,
            )
    await callback.answer("granted")


@router.callback_query(F.data.startswith("adm:rc:"))
async def confirm_revoke(callback: CallbackQuery) -> None:
    user_id = int(callback.data.split(":")[2])
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Confirm revoke", callback_data=f"adm:r:{user_id}"
                ),
                InlineKeyboardButton(text="Cancel", callback_data="adm:stats"),
            ]
        ]
    )
    await callback.message.answer("Revoke free access?", reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("adm:r:"))
async def revoke_id(callback: CallbackQuery) -> None:
    user_id = int(callback.data.split(":")[2])
    async with session_scope() as session:
        user = await session.get(User, user_id)
        fallback = "none"
        if user:
            fallback = await revoke_free(
                session, telegram_id=user.telegram_id, by_admin_id=callback.from_user.id
            )
    await callback.message.answer(f"Revoked. Fallback: {fallback}")
    await callback.answer()


@router.callback_query(F.data.startswith("adm:p:"))
async def pause_id(callback: CallbackQuery) -> None:
    user_id = int(callback.data.split(":")[2])
    async with session_scope() as session:
        user = await session.get(User, user_id)
        if user:
            user.paused = not user.paused
            user.pause_reason = "admin" if user.paused else None
    await callback.answer("ok")


@router.callback_query(F.data == "adm:delete")
async def ask_delete(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminFSM.delete)
    await callback.message.answer("Send telegram id to delete")
    await callback.answer()


@router.callback_query(F.data.startswith("adm:d:"))
async def confirm_delete(callback: CallbackQuery) -> None:
    user_id = int(callback.data.split(":")[2])
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Confirm", callback_data=f"adm:dx:{user_id}"),
                InlineKeyboardButton(text="Cancel", callback_data="adm:stats"),
            ]
        ]
    )
    await callback.message.answer(
        "Delete this user? They can start a new trial. Use pause instead if you want to block them.",
        reply_markup=kb,
    )
    await callback.answer()


async def hard_delete_user(session, user: User) -> None:
    grants = list(
        (
            await session.execute(
                select(AccessGrant).where(
                    AccessGrant.revoked_at.is_(None),
                    AccessGrant.telegram_id == user.telegram_id,
                )
            )
        ).scalars()
    )
    for grant in grants:
        grant.revoked_at = now()
    await session.execute(
        Payment.__table__.update()
        .where(Payment.user_id == user.id)
        .values(user_id=None, telegram_user_id=user.telegram_id)
    )
    await track(session, None, "user_deleted", telegram_id=user.telegram_id)
    await session.delete(user)


@router.callback_query(F.data.startswith("adm:dx:"))
async def do_delete(callback: CallbackQuery) -> None:
    user_id = int(callback.data.split(":")[2])
    async with session_scope() as session:
        user = await session.get(User, user_id)
        if user:
            await hard_delete_user(session, user)
    await callback.message.answer("Deleted")
    await callback.answer()


@router.message(AdminFSM.delete)
async def delete_from_text(message: Message, state: FSMContext) -> None:
    await state.clear()
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("Need a numeric id")
        return
    async with session_scope() as session:
        user = await session.scalar(select(User).where(User.telegram_id == int(raw)))
        if user:
            await hard_delete_user(session, user)
    await message.answer("Deleted")


def _admin_cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Скасувати", callback_data="adm:cancel")]
        ]
    )


@router.callback_query(F.data == "adm:cancel")
async def admin_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.answer("Скасовано.")
    await callback.answer()


@router.callback_query(F.data == "adm:feedback")
async def admin_feedback_list(callback: CallbackQuery) -> None:
    async with session_scope() as session:
        rows = list(
            (
                await session.execute(
                    select(FeedbackMessage, User)
                    .join(User, User.id == FeedbackMessage.user_id)
                    .order_by(FeedbackMessage.created_at.desc())
                    .limit(10)
                )
            ).all()
        )
    if not rows:
        await callback.message.answer("Зворотний зв'язок: поки немає повідомлень.")
        await callback.answer()
        return
    lines = ["💬 <b>Зворотний зв'язок</b>", ""]
    for item, user in rows:
        who = f"@{user.username}" if user.username else str(user.telegram_id)
        when = item.created_at.strftime("%d.%m %H:%M") if item.created_at else "-"
        snippet = escape_html((item.text or "")[:80])
        lines.append(
            f"• {escape_html(item.category)} · {escape_html(who)} · {when}\n{snippet}"
        )
    await callback.message.answer("\n".join(lines))
    await callback.answer()


@router.callback_query(F.data.startswith("uf:reply:"))
async def ask_feedback_reply(callback: CallbackQuery, state: FSMContext) -> None:
    feedback_id = int(callback.data.split(":")[2])
    await state.set_state(AdminFSM.feedback_reply)
    await state.update_data(feedback_id=feedback_id)
    await callback.message.answer(
        "Напиши відповідь користувачу.", reply_markup=_admin_cancel_kb()
    )
    await callback.answer()


@router.message(AdminFSM.feedback_reply)
async def send_feedback_reply(message: Message, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    await state.clear()
    feedback_id = int(data.get("feedback_id") or 0)
    reply = (message.text or "").strip()
    if not reply:
        await message.answer("Порожня відповідь. Спробуй ще раз з кнопки «Відповісти».")
        return
    async with session_scope() as session:
        row = await session.get(FeedbackMessage, feedback_id)
        if row is None:
            await message.answer("Повідомлення не знайдено.")
            return
        user = await session.get(User, row.user_id)
        if user is None:
            await message.answer("Користувача не знайдено.")
            return
        telegram_id = user.telegram_id
        lang = user.lang
        row.reply_text = reply
        row.replied_at = now()
    try:
        await bot.send_message(
            telegram_id,
            f"{t('FEEDBACK_REPLY_PREFIX', lang)}\n{escape_html(reply)}",
        )
    except Exception:
        await message.answer("Не вдалося надіслати відповідь.")
        return
    await message.answer("Відповідь надіслано.")


@router.callback_query(F.data == "adm:health")
async def health(callback: CallbackQuery) -> None:
    settings = get_settings()
    async with session_scope() as session:
        spend = await spent_today(session)
        failed = list(
            (
                await session.execute(select(Channel).where(Channel.status == FAILED))
            ).scalars()
        )
        total = await session.scalar(select(func.count(Channel.id))) or 0
        payments = await session.scalar(select(func.count(Payment.id))) or 0
        beats = {
            row.job: row
            for row in (await session.execute(select(WorkerHeartbeat))).scalars()
        }
        last_collect = max(
            (
                c.last_collected_at
                for c in (await session.execute(select(Channel))).scalars()
                if c.last_collected_at
            ),
            default=None,
        )
    alert = ""
    if total > settings.soft_channel_alert_threshold:
        alert = f"\nSOFT ALERT: {total} channels"
    fail_lines = "\n".join(f"{c.tg_handle}: {c.error}" for c in failed[:10])
    extract = beats.get("extract")
    digest = beats.get("digest")
    await callback.message.answer(
        f"monitor_connected={monitor_connected()}\n"
        f"last_collect={last_collect}\n"
        f"last_extract={getattr(extract, 'last_ok_at', None)}\n"
        f"last_digest={getattr(digest, 'last_ok_at', None)}\n"
        f"spend_today=${float(spend):.4f} / ${settings.daily_usd_budget:.2f}\n"
        f"failed={len(failed)} payments={payments}{alert}\n{fail_lines}"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm:keep:"))
async def keep_paused(callback: CallbackQuery) -> None:
    await callback.answer("kept paused")


@router.callback_query(F.data.startswith("adm:resume:"))
async def admin_resume(callback: CallbackQuery) -> None:
    user_id = int(callback.data.split(":")[2])
    async with session_scope() as session:
        user = await session.get(User, user_id)
        if user:
            user.paused = False
            user.pause_reason = None
    await callback.answer("resumed")
