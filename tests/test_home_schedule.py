from datetime import date
from unittest.mock import Mock

import pytest

from app.services.home_schedule_service import load_home_schedule


@pytest.mark.parametrize(("today", "requested", "expected"), [
    ("2027-02-26", None, "2027-02-27"),          # winter break
    ("2027-02-27", None, "2027-02-27"),          # match today
    ("2027-06-01", None, "2027-05-30"),          # season complete
    ("2027-02-26", "2026-07-18", "2026-07-18"),  # explicit opening day
    ("2027-02-26", "2027-02-25", "2027-02-27"),  # removed or foreign match day
    ("2027-02-26", "invalid", "2027-02-27"),
])
def test_selects_an_available_match_day(today, requested, expected):
    dates = [date.fromisoformat(d) for d in ("2026-07-18", "2027-02-27", "2027-05-30")]
    cur = Mock()
    cur.fetchall.side_effect = [[(day,) for day in dates], []]
    _, available, selected = load_home_schedule(cur, 7, True, requested, date.fromisoformat(today))
    assert available == dates
    assert selected.isoformat() == expected


def test_empty_tournament_has_no_selectable_day():
    cur = Mock()
    cur.fetchall.return_value = []
    assert load_home_schedule(cur, 7, True, "2027-02-27", date(2027, 2, 27)) == ([], [], None)
