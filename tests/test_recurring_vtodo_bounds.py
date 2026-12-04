"""RFC 4791 section 9.9 VTODO table for recurring tasks.

``test_rfc4791_time_range_matrix`` checks the table for single tasks.  A
recurring task should match exactly where a single task at the occurrence's
time would, also on the ``<=`` / ``>=`` boundaries of the table.  The
occurrence under test is the third of a daily series, so it is only found
through the recurrence expansion.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from icalendar import Calendar, Todo

from icalendar_searcher import Searcher

from .test_rfc4791_time_range_matrix import RANGES, T0, TODO_CASES, H, Oracle

## The cases with a DTSTART, which an RRULE requires.  The invalid forms
## (negative DURATION, DUE before DTSTART) are left out.
RECURRING_CASES = [
    "DTSTART+DURATION",
    "DTSTART+DUE",
    "DTSTART only",
    "zero DURATION",
    "DUE equal to DTSTART",
]

DAY = timedelta(days=1)


def _recurring(props: dict[str, Any]) -> Todo:
    """A daily task whose third occurrence has ``props``' timestamps."""
    todo = Todo()
    todo.add("uid", "recurring-matrix-test")
    todo.add("dtstamp", T0)
    for key, value in props.items():
        todo.add(key, value - 2 * DAY if isinstance(value, datetime) else value)
    todo.add("rrule", {"freq": "daily", "count": 5})
    return todo


def _searcher(start: datetime, end: datetime, **kwargs: Any) -> Searcher:
    return Searcher(todo=True, start=start, end=end, include_completed=True, **kwargs)


def _oracle(name: str) -> Oracle:
    return TODO_CASES[name][1]


@pytest.mark.parametrize("name", RECURRING_CASES)
@pytest.mark.parametrize("start,end", RANGES)
def test_recurring_vtodo_matrix(
    request: pytest.FixtureRequest, name: str, start: datetime, end: datetime
) -> None:
    props = TODO_CASES[name][0]

    found = bool(_searcher(start, end).check_component(_recurring(props)))

    ## Tests failing as of 2026-12 due to an upstream issue.  The problem is
    ## considered to be marginal, so XFAIL until it's fixed upstream.
    if (name == "DTSTART+DURATION" and props["dtstart"] + props["duration"] == start) or (
        name == "DTSTART only" and end == props["dtstart"]
    ):
        request.applymarker(
            pytest.mark.xfail(
                reason="fails due to upstream bug - https://github.com/niccokunzmann/python-recurring-ical-events/issues/315",
                strict=True,
            )
        )

    assert found == _oracle(name)(start, end)


@pytest.mark.parametrize("name", RECURRING_CASES)
@pytest.mark.parametrize("start,end", RANGES)
def test_recurring_vtodo_matrix_expanded(
    request: pytest.FixtureRequest, name: str, start: datetime, end: datetime
) -> None:
    """With ``expand=True``, the matching occurrence is returned, once."""
    props = TODO_CASES[name][0]

    ## Upstream bug has to be fixed before this can pass
    if (name == "DTSTART only" and end == props["dtstart"]) or (
        name == "DTSTART+DURATION" and start == props["dtstart"] + props["duration"]
    ):
        request.applymarker(
            pytest.mark.xfail(
                reason="fails due to upstream bug - https://github.com/niccokunzmann/python-recurring-ical-events/issues/315",
                strict=True,
            )
        )

    cal = Calendar()
    cal.add_component(_recurring(props))
    result = _searcher(start, end, expand=True).filter_calendar(cal)
    occurrences = [] if result is None else [c for c in result.subcomponents if c.name == "VTODO"]
    if _oracle(name)(start, end):
        assert [o.start for o in occurrences] == [T0]
    else:
        assert occurrences == []


@pytest.mark.xfail(
    reason="https://github.com/niccokunzmann/python-recurring-ical-events/issues/315", strict=True
)
def test_review_repro_duration_end_equals_search_start() -> None:
    """DTSTART+DURATION ending exactly at the search start.  RFC row (Y, Y, N): ``start <= DTSTART+DURATION``."""
    todo = _recurring({"dtstart": T0, "duration": 2 * H})
    assert _searcher(T0 + 2 * H, T0 + 3 * H).check_component(todo)
