import time

from scripts.simulate import GROUPS, run


async def test_simulation_invariants():
    started = time.monotonic()
    summary = await run(21)
    elapsed = time.monotonic() - started
    assert summary["users"] == sum(GROUPS.values())
    assert summary["users"] == 44
    assert summary["violations"] == []
    assert elapsed < 90
    trip = await run(tiny_budget=True)
    assert trip["tiny_budget"] is True
    assert trip["violations"] == []
