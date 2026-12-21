from oppfilter.models import PostAnalysis
from oppfilter.translate import ensure_english
from tests.fakes.llm import FakeAnthropic


async def test_translate_once_then_cached(session, monkeypatch):
    fake = FakeAnthropic()
    monkeypatch.setattr("oppfilter.llm.get_client", lambda: fake)
    a = PostAnalysis(
        post_id=1,
        is_opportunity=True,
        description_uk="Опис",
        model="claude-haiku-4-5",
        topic_tags=["startups"],
    )
    # translate.ensure_english uses analyses already loaded; persist via dummy ids
    result = await ensure_english(session, [a])
    assert fake.calls_for("translate")
    a.description_en = "English description"
    fake.calls.clear()
    await ensure_english(session, [a])
    assert fake.calls_for("translate") == []
    assert result[1] in {None, "English description"}
