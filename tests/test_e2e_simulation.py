from scripts.simulate import SimUser, entitled, run


def test_simulation_invariants():
    summary = run(21)
    assert summary["users"] == 40
    assert summary["extract_calls"] == 25 * 21
    assert summary["violations"] == []
    assert summary["paused_no"] == 6
    assert summary["paused_silent"] == 5
    trial = SimUser("trial_pay", onboarded_day=0)
    assert entitled(trial, 6) is True
    assert entitled(trial, 7) is False
    free = SimUser("free")
    assert entitled(free, 20) is True
