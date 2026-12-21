"""Table-driven is_entitled and digest ranker gating."""

from __future__ import annotations

from datetime import timedelta

import pytest

from oppfilter.clock import now
from oppfilter.models import ACTIVE, EXPIRED, FREE, TRIAL, User


@pytest.mark.parametrize(
    "status,paused,onboarded,until_delta,trial_delta,expected",
    [
        (TRIAL, False, True, None, 1, True),
        (TRIAL, False, True, None, -1, False),
        (TRIAL, False, False, None, 1, False),
        (TRIAL, True, True, None, 1, False),
        (ACTIVE, False, True, 1, None, True),
        (ACTIVE, False, True, -1, None, False),
        (FREE, False, True, None, None, True),
        (FREE, True, True, None, None, False),
        (EXPIRED, False, True, None, None, False),
    ],
)
def test_is_entitled_table(status, paused, onboarded, until_delta, trial_delta, expected):
    t = now()
    user = User(
        telegram_id=1,
        subscription_status=status,
        paused=paused,
        onboarded_at=t if onboarded else None,
        subscription_until=(t + timedelta(days=until_delta))
        if until_delta is not None
        else None,
        trial_ends_at=(t + timedelta(days=trial_delta))
        if trial_delta is not None
        else None,
    )
    assert user.is_entitled(t) is expected
