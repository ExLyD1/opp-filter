"""
All user-facing Ukrainian copy, in one place.

Kept separate from the handlers so wording can be tuned without touching
logic, and so a second language is a second dict rather than a rewrite
(users.lang already exists for that).

Emoji convention: one per field label or menu entry, none inside sentences.
Enough to make the bot feel alive, not so many that a card stops being
scannable.
"""

from datetime import date

from oppfilter.config import get_settings
from oppfilter.escaping import escape_html

_s = get_settings()


WELCOME = (
    "👋 <b>Привіт!</b> Я допоможу тобі не пропустити можливості — "
    "стипендії, стажування, хакатони, гранти, обміни.\n\n"
    "📡 Я читаю десятки Telegram-каналів замість тебе і надсилаю "
    "<b>тільки те, що підходить саме тобі</b> — за віком, інтересами "
    "й форматом. Ніякого потоку постів: короткі дайджести 3 рази на день — "
    "вранці, вдень і ввечері (можна змінити в налаштуваннях)."
)

ASK_ABOUT = (
    "✍️ <b>Розкажи трохи про себе</b> — і я зрозумію, що тобі підбирати.\n\n"
    "Два способи, обирай зручніший:\n"
    "• напиши одним повідомленням, звичайними словами\n"
    "• або просто надішли своє <b>резюме файлом</b> 📎 (PDF)\n\n"
    "Наприклад:\n"
    "<i>«Мені 19, вчуся на програміста в Києві. Цікавлять стартапи, "
    "IT та хакатони. Готовий і онлайн, і офлайн у Європі.»</i>"
)

PROFILE_THINKING = "🧠 Читаю твій профіль..."
CV_THINKING = "📄 Читаю твоє резюме..."

PROFILE_FAILED = (
    "😕 Щось не вдалося розібрати. Спробуй описати себе ще раз — вік, місто, чим цікавишся."
)

CV_NOT_PDF = (
    "📄 Поки що я вмію читати лише <b>PDF</b>. "
    "Надішли резюме у PDF — або просто опиши себе текстом."
)

CV_TOO_BIG = (
    "📄 Файл завеликий (максимум 15 МБ). Спробуй стиснути PDF або опиши себе текстом."
)

CV_UNREADABLE = (
    "😕 Не вдалося прочитати цей PDF — можливо, це скан без тексту.\n\n"
    "Опиши себе текстом, будь ласка — так теж чудово працює."
)

CV_UPDATED = "✅ Профіль оновлено з резюме!"

ASK_BIRTH_YEAR = (
    "🎂 Ще одне: коли ти народився/лася?\n\n"
    "Це важливо — багато можливостей мають вікові обмеження, "
    "і без дати я не зможу відсіяти ті, куди тебе просто не візьмуть.\n\n"
    "Напиши дату, наприклад <code>14.03.2006</code>, або хоча б рік — "
    "<code>2006</code>."
)

BAD_BIRTH_YEAR = (
    "🤔 Напиши дату у форматі <code>ДД.ММ.РРРР</code> "
    "або хоча б рік, наприклад <code>2006</code>."
)


def profile_summary(
    birth_year: int | None,
    city: str | None,
    tags: list[str],
    birth_date: date | None = None,
) -> str:
    from oppfilter.taxonomy import label

    lines = ["✅ <b>Готово! Ось як я тебе зрозумів:</b>", ""]
    if birth_date:
        lines.append(f"🎂 Дата народження: <b>{birth_date.strftime('%d.%m.%Y')}</b>")
    elif birth_year:
        lines.append(f"🎂 Рік народження: <b>{birth_year}</b>")
    if city:
        lines.append(f"📍 Місто: <b>{escape_html(city)}</b>")
    if tags:
        lines.append("🎯 Інтереси: <b>" + ", ".join(label(t) for t in tags) + "</b>")
    lines.append("")
    lines.append("Це завжди можна змінити в меню «Профіль».")
    return "\n".join(lines)


def pack_activated(count: int) -> str:
    return (
        f"✅ <b>Все готово!</b> Стежу за <b>{count}</b> каналами з можливостями.\n\n"
        "Перший дайджест прийде у найближчий слот — 9:00, 14:00 або 20:00 ☀️"
    )


def trial_notice(days: int) -> str:
    return (
        f"🎁 У тебе <b>{days} дні безкоштовно</b> — з усіма можливостями.\n\n"
        "Далі — підписка, бо кожен пост аналізує платний AI, "
        "а бота веде жива людина, не корпорація 🙂"
    )


MENU_TITLE = "🏠 <b>Головне меню</b>"

BTN_PROFILE = "👤 Профіль"
BTN_CHANNELS = "📡 Канали"
BTN_SETTINGS = "⚙️ Сповіщення"
BTN_BACKFILL = "🔎 Що я пропустив"
BTN_BILLING = "⭐ Підписка"
BTN_HELP = "❓ Допомога"

HELP = (
    "❓ <b>Як це працює</b>\n\n"
    "1️⃣ Ти описуєш себе — текстом або резюме 📎 (PDF).\n"
    "2️⃣ Я читаю канали з можливостями цілодобово.\n"
    "3️⃣ Кожен пост аналізую один раз: що це, для кого, до якої дати.\n"
    "4️⃣ Надсилаю лише те, що підходить саме тобі — 3 рази на день.\n\n"
    "👍 / 👎 під картками допомагають мені підбирати точніше.\n\n"
    "✏️ Щоб оновити профіль — просто надішли новий опис або нове резюме.\n\n"
    "Команди:\n"
    "/menu — головне меню\n"
    "/paysupport — питання щодо оплати\n"
    "/delete_me — видалити мої дані"
)


def channels_list(names: list[str], pack_count: int, own_count: int) -> str:
    if not names:
        return (
            "📡 Поки що жодного каналу не підключено.\n\n"
            "Увімкни добірку «Можливості» або додай свої канали 👇"
        )
    listed = "\n".join(f"• {escape_html(n)}" for n in names[:30])
    more = f"\n…і ще {len(names) - 30}" if len(names) > 30 else ""
    parts = []
    if pack_count:
        parts.append(f"📦 добірка: {pack_count}")
    if own_count:
        parts.append(f"➕ твої: {own_count}")
    breakdown = "  ".join(parts)
    return f"📡 <b>Стежу за {len(names)} каналами</b>\n{breakdown}\n\n{listed}{more}"


def profile_detail(profile) -> str:
    """
    The full profile screen -- everything the ranker is given, so the user can
    see exactly what the matching is based on and correct it if it is wrong.
    """
    from oppfilter.taxonomy import label

    p = profile
    lines = ["👤 <b>Твій профіль</b>", ""]
    if p.birth_date:
        lines.append(f"🎂 Дата народження: <b>{p.birth_date.strftime('%d.%m.%Y')}</b>")
    elif p.birth_year:
        lines.append(f"🎂 Рік народження: <b>{p.birth_year}</b>")
    if p.city or p.country:
        where = ", ".join(escape_html(x) for x in (p.city, p.country) if x)
        lines.append(f"📍 Локація: <b>{where}</b>")
    if p.citizenship:
        lines.append(f"🛂 Громадянство: <b>{escape_html(p.citizenship)}</b>")
    if p.education_level:
        lines.append(f"🎓 Освіта: <b>{escape_html(p.education_level)}</b>")
    if p.career_stage:
        lines.append(f"📈 Етап: <b>{escape_html(p.career_stage)}</b>")
    if p.current_role:
        lines.append(f"💼 Зараз: <b>{escape_html(p.current_role)}</b>")
    if p.languages:
        lines.append(f"🗣 Мови: <b>{escape_html(', '.join(p.languages))}</b>")
    if p.skills:
        lines.append(f"🛠 Навички: <b>{escape_html(', '.join(p.skills))}</b>")
    if p.interest_tags:
        lines.append(
            "🎯 Інтереси: <b>" + ", ".join(label(t) for t in p.interest_tags) + "</b>"
        )
    if p.experience:
        lines += ["", f"<b>💼 Досвід</b>\n{escape_html(p.experience)}"]
    if p.achievements:
        lines += ["", f"<b>🏆 Досягнення</b>\n{escape_html(p.achievements)}"]
    if p.goals:
        lines += ["", f"<b>🎯 Цілі</b>\n{escape_html(p.goals)}"]
    if p.constraints:
        lines += ["", f"<b>📌 Обмеження та плани</b>\n{escape_html(p.constraints)}"]
    if p.cv_summary:
        lines += ["", f"<b>📝 Підсумок</b>\n<i>{escape_html(p.cv_summary)}</i>"]
    lines += [
        "",
        "✏️ Щоб оновити — надішли новий опис себе або своє резюме 📎 (PDF) прямо сюди.",
    ]
    return "\n".join(lines)


BTN_ADD_CHANNEL = "➕ Додати канал"
BTN_ENABLE_PACK = "📦 Увімкнути добірку «Можливості»"
BTN_REMOVE_CHANNEL = "🗑 Прибрати канал"

ASK_CHANNEL_LINK = (
    "➕ <b>Надішли посилання на канал</b>\n\n"
    "Наприклад: <code>@channelname</code> або "
    "<code>https://t.me/channelname</code>\n\n"
    "Можна кілька — кожен з нового рядка."
)


def channels_added(
    added: list[str], pending: list[str], already: list[str], failed: list[str]
) -> str:
    lines = []
    if added:
        lines.append(
            "✅ <b>Додано:</b>\n" + "\n".join(f"• {escape_html(c)}" for c in added)
        )
    if pending:
        lines.append(
            "⏳ <b>Перевіряю:</b>\n"
            + "\n".join(f"• {escape_html(c)}" for c in pending)
            + "\n\n<i>Почну показувати звідти можливості, "
            "щойно переконаюсь, що можу його читати.</i>"
        )
    if already:
        lines.append(
            "ℹ️ <b>Вже стежу:</b>\n" + "\n".join(f"• {escape_html(c)}" for c in already)
        )
    if failed:
        lines.append(
            "❌ <b>Не вдалося:</b>\n"
            + "\n".join(f"• {escape_html(c)}" for c in failed)
            + "\n\n<i>Приватні канали я поки читати не можу — "
            "тільки публічні.</i>"
        )
    return "\n\n".join(lines) or "🤔 Не знайшов жодного посилання на канал."


def channel_removed(name: str) -> str:
    return f"🗑 Прибрав {escape_html(name)} — більше не стежу за ним для тебе."


PACK_ALREADY_ON = "📦 Добірка вже увімкнена."


BACKFILL_PICK = "🔎 За який період пошукати те, що ти міг пропустити?"
BACKFILL_RUNNING = "🔎 Шукаю..."
BACKFILL_EMPTY = "🤷 Нічого нового не знайшов за цей період."
BACKFILL_COOLDOWN = "⏳ Цю кнопку можна натискати раз на добу. Спробуй завтра!"

SETTINGS_TITLE = "⚙️ <b>Сповіщення</b>"
SETTINGS_PAUSED = "⏸ Сповіщення на паузі"
SETTINGS_ACTIVE = "▶️ Сповіщення увімкнені"

DELETED = "🗑 Готово — твій профіль і всі дані видалені. Щоб почати заново: /start"


PAYWALL = (
    "⭐ <b>Пробний період завершився</b>\n\n"
    "Щоб і далі отримувати підібрані можливості, потрібна підписка.\n\n"
    "Кожен пост аналізує платний AI — підписка покриває саме це."
)


def billing_offer(status: str, until: str | None) -> str:
    head = {
        "trial": f"🎁 Пробний період — до <b>{until}</b>",
        "active": f"✅ Підписка активна до <b>{until}</b>",
        "expired": "⭐ Підписка неактивна",
    }.get(status, "⭐ Підписка")
    return (
        f"{head}\n\n"
        f"<b>Тарифи:</b>\n"
        f"• Місяць — {_s.price_stars_monthly} ⭐\n"
        f"• 3 місяці — {_s.price_stars_quarterly} ⭐ (вигідніше)\n\n"
        "Оплата — зірками Telegram, прямо тут."
    )


INVOICE_TITLE_MONTH = "Підписка на місяць"
INVOICE_TITLE_QUARTER = "Підписка на 3 місяці"
INVOICE_DESC = (
    "Персональний AI-фільтр можливостей: дайджести під твій профіль 3 рази на день."
)


def payment_ok(until: str) -> str:
    return (
        f"🎉 Дякую! Підписка активна до <b>{until}</b>.\n\n"
        "Дайджести продовжать приходити щоранку ☀️"
    )


PAYSUPPORT = (
    "💬 <b>Питання щодо оплати</b>\n\n"
    "Якщо щось пішло не так з підпискою — напиши сюди, "
    "і я розберуся вручну.\n\n"
    "Повернення коштів можливе протягом 14 днів після оплати."
)

NOT_ENTITLED = "⭐ Ця функція доступна з активною підпискою. Тисни «Підписка» в меню."
