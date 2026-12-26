from aiogram.fsm.storage.base import StorageKey

from oppfilter.fsm_storage import PostgresStorage


async def test_fsm_set_get_clear(session):
    storage = PostgresStorage()
    key = StorageKey(bot_id=1, chat_id=2, user_id=3)
    await storage.set_state(key, "Onboarding:profile")
    await storage.set_data(key, {"n": 1})
    assert await storage.get_state(key) == "Onboarding:profile"
    assert await storage.get_data(key) == {"n": 1}
    await storage.set_state(key, None)
    await storage.set_data(key, {})
    assert await storage.get_state(key) is None
    assert await storage.get_data(key) == {}
