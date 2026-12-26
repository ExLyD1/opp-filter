"""Admin gate: non-admins are ignored; pagination and filters work."""

from __future__ import annotations

from oppfilter.admin_stats import collect_stats
from oppfilter.bot.admin import PAGE, _filter_users, paginate, router, users_page
from oppfilter.models import FREE, TRIAL, User
from tests.factories import make_user
from tests.fakes.telegram import make_callback
from tests.handler_support import Recorder, patch_replies


def test_admin_router_has_admin_filter():
    assert router.message.handlers
    assert router.callback_query.handlers
    assert router.message.handlers[0].filters


def test_pagination_boundaries():
    users = [make_user(telegram_id=i) for i in range(25)]
    assert PAGE == 10
    assert paginate(users, 0) == users[0:10]
    assert paginate(users, 1) == users[10:20]
    assert paginate(users, 2) == users[20:25]
    assert paginate([], 0) == []
    assert paginate(users[:1], 0) == users[:1]
    assert len(paginate(users[:11], 1)) == 1


def test_filters_return_right_sets():
    users = [
        make_user(telegram_id=1, status=TRIAL),
        make_user(telegram_id=2, status=FREE),
        make_user(telegram_id=3, status="active"),
    ]
    users[2].paused = True
    users.append(make_user(telegram_id=4, status=TRIAL))
    users[-1].onboarded_at = None
    assert len(_filter_users(users, "trial")) == 2
    assert len(_filter_users(users, "free")) == 1
    assert len(_filter_users(users, "paused")) == 1
    assert len(_filter_users(users, "all")) == 4
    assert len(_filter_users(users, "new")) == 1


async def test_non_admin_filter_rejects():
    from oppfilter.bot.admin import IsAdmin
    from tests.fakes.telegram import make_callback, make_message

    filt = IsAdmin()
    msg = make_message(1, "/admin")
    assert await filt(msg) is False
    cb = make_callback(1, "adm:stats")
    assert await filt(cb) is False


async def test_stats_queries_seeded_counts(session):
    session.add(make_user(telegram_id=11, status=FREE))
    session.add(make_user(telegram_id=12, status=TRIAL))
    await session.commit()
    data = await collect_stats(session, "all")
    assert data["new_users"] == 2
    assert data["free"] == 1


async def _seed_users(session, n: int) -> None:
    for i in range(n):
        session.add(make_user(telegram_id=2000 + i, status=TRIAL if i % 2 == 0 else FREE))
    await session.commit()


async def test_users_page_db_pagination(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    await users_page(make_callback(1, "adm:users:0:all"))
    assert any("Користувачі" in t and "(0)" in t for t in recorder.texts)

    await _seed_users(session, 1)
    recorder.texts.clear()
    recorder.markups.clear()
    await users_page(make_callback(1, "adm:users:0:all"))
    assert any("Користувачі" in t and "(1)" in t for t in recorder.texts)

    # rebuild with 10, 11, 25
    from sqlalchemy import delete

    await session.execute(delete(User))
    await session.commit()
    await _seed_users(session, 10)
    recorder.markups.clear()
    recorder.texts.clear()
    await users_page(make_callback(1, "adm:users:0:all"))
    labels = recorder.keyboard_labels()
    assert "Далі ▶️" not in labels

    await session.execute(delete(User))
    await session.commit()
    await _seed_users(session, 11)
    recorder.markups.clear()
    await users_page(make_callback(1, "adm:users:0:all"))
    assert "Далі ▶️" in recorder.keyboard_labels()
    recorder.markups.clear()
    await users_page(make_callback(1, "adm:users:1:all"))
    assert "◀️ Назад" in recorder.keyboard_labels()

    await session.execute(delete(User))
    await session.commit()
    await _seed_users(session, 25)
    recorder.texts.clear()
    await users_page(make_callback(1, "adm:users:2:all"))
    assert any("Користувачі" in t and "(25)" in t for t in recorder.texts)
    recorder.markups.clear()
    recorder.texts.clear()
    await users_page(make_callback(1, "adm:users:0:free"))
    assert any("Користувачі" in t and "(12)" in t for t in recorder.texts)
