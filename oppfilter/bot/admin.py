"""Admin panel. Included before generic menu routers. Non-admins are ignored."""

from __future__ import annotations

from datetime import timedelta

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
from oppfilter.admin_stats import (
    collect_stats,
    format_kyiv,
    format_relative,
    funnel_counts,
    render_funnel,
    render_stats,
)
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

STATUS_UK = {
    TRIAL: "пробний",
    FREE: "безкоштовний",
    ACTIVE: "платний",
    EXPIRED: "термін закінчився",
}
GRANT_STATUS_UK = {
    "created": "доступ видано",
    "upgraded_existing": "користувача переведено на безкоштовний доступ",
    "already_granted": "уже має безкоштовний доступ",
    "invalid": "некоректні дані",
}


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


def _admin_cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Скасувати", callback_data="adm:cancel")]
        ]
    )


def period_kb(window: str = "all") -> InlineKeyboardMarkup:
    buttons = [
        ("day", "день"),
        ("week", "тиждень"),
        ("month", "місяць"),
        ("all", "усе"),
    ]
    row = []
    for key, label in buttons:
        mark = (
            "• "
            if window in {key, {"day": "today", "week": "7d", "month": "30d"}.get(key, key)}
            else ""
        )
        row.append(
            InlineKeyboardButton(text=f"{mark}{label}", callback_data=f"adm:stats:{key}")
        )
    return InlineKeyboardMarkup(inline_keyboard=[row])


def admin_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📊 Статистика", callback_data="adm:stats"),
                InlineKeyboardButton(
                    text="👥 Користувачі", callback_data="adm:users:0:all"
                ),
            ],
            [
                InlineKeyboardButton(text="🎁 Видати доступ", callback_data="adm:grant"),
                InlineKeyboardButton(text="🚫 Забрати доступ", callback_data="adm:revoke"),
            ],
            [
                InlineKeyboardButton(
                    text="🗑 Видалити користувача", callback_data="adm:delete"
                ),
                InlineKeyboardButton(text="🩺 Стан системи", callback_data="adm:health"),
            ],
            [
                InlineKeyboardButton(
                    text="💬 Зворотний зв'язок", callback_data="adm:feedback"
                ),
            ],
        ]
    )


def user_status_label(user: User) -> str:
    if user.paused:
        return "на паузі"
    if user.onboarded_at is None:
        return "ще не пройшов онбординг"
    if user.subscription_status == TRIAL:
        until = format_kyiv(user.trial_ends_at) if user.trial_ends_at else "немає дати"
        return f"пробний до {until}"
    if user.subscription_status == FREE:
        return "безкоштовний"
    if user.subscription_status == ACTIVE:
        until = (
            format_kyiv(user.subscription_until)
            if user.subscription_until
            else "немає дати"
        )
        return f"платний до {until}"
    if user.subscription_status == EXPIRED:
        return "термін закінчився"
    return STATUS_UK.get(user.subscription_status, user.subscription_status)


def short_status(user: User) -> str:
    if user.paused:
        return "на паузі"
    if user.onboarded_at is None:
        return "новий"
    return STATUS_UK.get(user.subscription_status, user.subscription_status)


@router.message(Command("admin"))
@router.message(Command("stats"))
async def open_admin(message: Message) -> None:
    await message.answer("🛠 <b>Адмін-панель</b>", reply_markup=admin_kb())


@router.callback_query(F.data == "adm:stats")
@router.callback_query(F.data.startswith("adm:stats:"))
async def stats(callback: CallbackQuery) -> None:
    window = "all"
    if callback.data and callback.data.startswith("adm:stats:"):
        window = callback.data.split(":")[2]
    async with session_scope() as session:
        data = await collect_stats(session, window)
        funnel = await funnel_counts(session)
    await callback.message.answer(
        render_stats(data) + "\n\n" + render_funnel(funnel),
        reply_markup=period_kb(window),
    )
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
        seen = format_relative(u.last_seen_at) if u.last_seen_at else "немає активності"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{label} · {short_status(u)} · {seen}",
                    callback_data=f"adm:user:{u.id}",
                )
            ]
        )
    nav = []
    if page > 0:
        nav.append(
            InlineKeyboardButton(
                text="◀️ Назад", callback_data=f"adm:users:{page - 1}:{chip}"
            )
        )
    if (page + 1) * PAGE < len(filtered):
        nav.append(
            InlineKeyboardButton(
                text="Далі ▶️", callback_data=f"adm:users:{page + 1}:{chip}"
            )
        )
    if nav:
        rows.append(nav)
    chips = [
        InlineKeyboardButton(text=name, callback_data=f"adm:users:0:{key}")
        for key, name in (
            ("all", "Усі"),
            ("trial", "Пробні"),
            ("free", "Безкоштовні"),
            ("paid", "Платні"),
            ("paused", "Пауза"),
            ("expired", "Закінчився"),
            ("new", "Без онбордингу"),
        )
    ]
    rows.append(chips[:4])
    rows.append(chips[4:])
    await callback.message.answer(
        f"👥 <b>Користувачі</b> ({len(filtered)})",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=rows
            or [[InlineKeyboardButton(text="Немає", callback_data="adm:stats")]]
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
        snapshot = {
            "id": user.id,
            "telegram_id": user.telegram_id,
            "username": user.username,
            "status": user_status_label(user),
            "lang": user.lang,
            "tz": user.tz,
            "tags": list(profile.interest_tags)
            if profile and profile.interest_tags
            else [],
            "channels": own or 0,
            "cards": cards or 0,
            "up": up or 0,
            "down": down or 0,
            "applied": applied or 0,
            "last_digest": user.last_digest_at,
        }
    username = f"@{snapshot['username']}" if snapshot["username"] else "немає"
    tags = ", ".join(snapshot["tags"]) if snapshot["tags"] else "немає"
    last_digest = (
        f"{format_kyiv(snapshot['last_digest'])} ({format_relative(snapshot['last_digest'])})"
        if snapshot["last_digest"]
        else "немає даних"
    )
    text = (
        "👤 <b>Картка користувача</b>\n\n"
        f"id: <code>{snapshot['telegram_id']}</code>\n"
        f"username: {escape_html(username)}\n"
        f"статус: {escape_html(snapshot['status'])}\n"
        f"мова: {escape_html(snapshot['lang'])}\n"
        f"часовий пояс: {escape_html(snapshot['tz'])}\n"
        f"теги: {escape_html(tags)}\n"
        f"канали: {snapshot['channels']}\n"
        f"надіслано карток: {snapshot['cards']}\n"
        f"👍 {snapshot['up']} / 👎 {snapshot['down']} / заявки: {snapshot['applied']}\n"
        f"останній дайджест: {last_digest}"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Дати безкоштовний доступ",
                    callback_data=f"adm:g:{snapshot['id']}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="Видалити", callback_data=f"adm:d:{snapshot['id']}"
                )
            ],
            [InlineKeyboardButton(text="Назад", callback_data="adm:users:0:all")],
        ]
    )
    await callback.message.answer(text, reply_markup=kb)
    await callback.answer()


def _parse_targets(raw: str) -> list[str]:
    return [p for p in raw.replace(",", " ").replace("\n", " ").split() if p]


@router.callback_query(F.data == "adm:cancel")
async def admin_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.answer("Скасовано.")
    await callback.answer()


@router.callback_query(F.data == "adm:grant")
async def ask_grant(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminFSM.grant)
    await callback.message.answer(
        "Надішли @username або числовий id людини.",
        reply_markup=_admin_cancel_kb(),
    )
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
            status = GRANT_STATUS_UK.get(result.status, result.status)
            lines.append(f"{escape_html(part)}: {escape_html(status)}")
            if result.status in {"created", "upgraded_existing"}:
                await track(
                    session,
                    result.user,
                    "grant_created",
                    telegram_id=message.from_user.id,
                )
    await message.answer("\n".join(lines) or "Некоректні дані.")


@router.message(Command("grant"))
async def grant_cmd(message: Message) -> None:
    bits = (message.text or "").split(maxsplit=2)
    if len(bits) < 2:
        await message.answer("Використання: /grant @name [нотатка]")
        return
    async with session_scope() as session:
        result = await grant_free(
            session,
            username=bits[1],
            by_admin_id=message.from_user.id,
            note=bits[2] if len(bits) > 2 else None,
        )
        await track(session, result.user, "grant_created", telegram_id=message.from_user.id)
    status = GRANT_STATUS_UK.get(result.status, result.status)
    await message.answer(escape_html(status))


@router.callback_query(F.data == "adm:revoke")
async def ask_revoke(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminFSM.revoke)
    await callback.message.answer(
        "Надішли @username або id, щоб забрати доступ.",
        reply_markup=_admin_cancel_kb(),
    )
    await callback.answer()


@router.message(AdminFSM.revoke)
async def do_revoke(message: Message, state: FSMContext) -> None:
    await state.clear()
    raw = (message.text or "").strip()
    async with session_scope() as session:
        fallback = await revoke_free(
            session,
            username=raw if not raw.lstrip("@").isdigit() else None,
            telegram_id=int(raw.lstrip("@")) if raw.lstrip("@").isdigit() else None,
            by_admin_id=message.from_user.id,
        )
        await track(session, None, "grant_revoked", telegram_id=message.from_user.id)
    status = STATUS_UK.get(fallback, fallback)
    await message.answer(f"Доступ забрано. Новий статус: {escape_html(str(status))}")


@router.message(Command("revoke"))
async def revoke_cmd(message: Message) -> None:
    bits = (message.text or "").split()
    if len(bits) < 2:
        await message.answer("Використання: /revoke @name")
        return
    async with session_scope() as session:
        fallback = await revoke_free(
            session, username=bits[1], by_admin_id=message.from_user.id
        )
    status = STATUS_UK.get(fallback, fallback)
    await message.answer(f"Доступ забрано. Новий статус: {escape_html(str(status))}")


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
    await callback.answer("доступ видано")


@router.callback_query(F.data.startswith("adm:rc:"))
async def confirm_revoke(callback: CallbackQuery) -> None:
    user_id = int(callback.data.split(":")[2])
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Підтвердити", callback_data=f"adm:r:{user_id}"),
                InlineKeyboardButton(text="Скасувати", callback_data="adm:cancel"),
            ]
        ]
    )
    await callback.message.answer("Забрати безкоштовний доступ?", reply_markup=kb)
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
    status = STATUS_UK.get(fallback, fallback)
    await callback.message.answer(
        f"Доступ забрано. Новий статус: {escape_html(str(status))}"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm:p:"))
async def pause_id(callback: CallbackQuery) -> None:
    user_id = int(callback.data.split(":")[2])
    async with session_scope() as session:
        user = await session.get(User, user_id)
        if user:
            user.paused = not user.paused
            user.pause_reason = "admin" if user.paused else None
    await callback.answer("готово")


@router.callback_query(F.data == "adm:delete")
async def ask_delete(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminFSM.delete)
    await callback.message.answer(
        "Надішли Telegram id користувача для видалення.",
        reply_markup=_admin_cancel_kb(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm:d:"))
async def confirm_delete(callback: CallbackQuery) -> None:
    user_id = int(callback.data.split(":")[2])
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Підтвердити", callback_data=f"adm:dx:{user_id}"),
                InlineKeyboardButton(text="Скасувати", callback_data="adm:cancel"),
            ]
        ]
    )
    await callback.message.answer(
        "Видалити цього користувача? Він зможе почати новий пробний період. "
        "Якщо треба заблокувати — краще постав на паузу.",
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
    from oppfilter.analytics import delete_user_events

    telegram_id = user.telegram_id
    await session.delete(user)
    await session.flush()
    await delete_user_events(session, telegram_id)


@router.callback_query(F.data.startswith("adm:dx:"))
async def do_delete(callback: CallbackQuery) -> None:
    user_id = int(callback.data.split(":")[2])
    async with session_scope() as session:
        user = await session.get(User, user_id)
        if user:
            await hard_delete_user(session, user)
    await callback.message.answer("Видалено.")
    await callback.answer()


@router.message(AdminFSM.delete)
async def delete_from_text(message: Message, state: FSMContext) -> None:
    await state.clear()
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("Потрібен числовий id.")
        return
    async with session_scope() as session:
        user = await session.scalar(select(User).where(User.telegram_id == int(raw)))
        if user:
            await hard_delete_user(session, user)
    await message.answer("Видалено.")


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
        await callback.message.answer(
            "💬 <b>Зворотний зв'язок</b>\n\nПоки немає повідомлень."
        )
        await callback.answer()
        return
    lines = ["💬 <b>Зворотний зв'язок</b>", ""]
    for item, user in rows:
        who = f"@{user.username}" if user.username else str(user.telegram_id)
        when = (
            f"{format_kyiv(item.created_at)} ({format_relative(item.created_at)})"
            if item.created_at
            else "немає дати"
        )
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
        alert = f"\n⚠️ М'яке попередження: {total} каналів"
    fail_lines = "\n".join(
        f"• {escape_html(c.tg_handle)}: {escape_html(c.error or '')}" for c in failed[:10]
    )
    extract = beats.get("extract")
    digest = beats.get("digest")
    collect_line = (
        f"{format_kyiv(last_collect)} ({format_relative(last_collect)})"
        if last_collect
        else "немає даних"
    )
    stale = ""
    if last_collect is not None and now() - last_collect > timedelta(hours=24):
        collect_line = f"⚠️ {collect_line}"
        stale = "\nЗбір давно не запускався"
    monitor = "підключений" if monitor_connected() else "не підключений"
    from oppfilter.session_guard import collection_paused

    paused, pause_reason = await collection_paused()
    pause_line = ""
    if paused:
        pause_line = (
            f"збір на паузі: так\nпричина: {escape_html(pause_reason or 'невідома')}\n"
        )
    await callback.message.answer(
        "🩺 <b>Стан системи</b>\n\n"
        f"моніторинг: {monitor}\n"
        f"{pause_line}"
        f"останній збір: {collect_line}{stale}\n"
        f"останнє витягування: {format_kyiv(getattr(extract, 'last_ok_at', None))}\n"
        f"останній дайджест: {format_kyiv(getattr(digest, 'last_ok_at', None))}\n"
        f"витрати сьогодні: ${float(spend):.4f} / ${settings.daily_usd_budget:.2f}\n"
        f"збої каналів: {len(failed)}\n"
        f"платежі: {payments}{alert}\n{fail_lines}"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm:keep:"))
async def keep_paused(callback: CallbackQuery) -> None:
    await callback.answer("залишено на паузі")


@router.callback_query(F.data.startswith("adm:resume:"))
async def admin_resume(callback: CallbackQuery) -> None:
    user_id = int(callback.data.split(":")[2])
    async with session_scope() as session:
        user = await session.get(User, user_id)
        if user:
            user.paused = False
            user.pause_reason = None
    await callback.answer("увімкнено")
