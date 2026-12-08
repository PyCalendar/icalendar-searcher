"""Tests for open findings from the review of filter(), filter_calendar()
and sort_calendar() (roadmap item 5.1, issue #15).

Each test is named after the finding it covers.  Tests for bugs that are
not fixed yet are marked ``xfail(strict=True)``: when a fix makes one pass,
pytest reports it as XPASS and fails, so remove the marker with the fix.
The issue tracker links here.  Tests that only close a coverage gap pass
already.
"""

import os
import time
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone

import pytest
from icalendar import Calendar, Event

from icalendar_searcher import Searcher

UTC = timezone.utc
JUNE_1 = datetime(2026, 6, 1, tzinfo=UTC)
JUNE_30 = datetime(2026, 6, 30, tzinfo=UTC)


def _cal(body: str) -> Calendar:
    return Calendar.from_ical(
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
        + body.replace("\n", "\r\n")
        + "END:VCALENDAR\r\n"
    )


## A daily series whose third occurrence (June 3) is moved from 10:00 to 15:00
MOVED = """BEGIN:VEVENT
UID:series
DTSTART:20260601T100000Z
DTEND:20260601T110000Z
RRULE:FREQ=DAILY;COUNT=5
SUMMARY:daily
END:VEVENT
BEGIN:VEVENT
UID:series
RECURRENCE-ID:20260603T100000Z
DTSTART:20260603T150000Z
DTEND:20260603T160000Z
SUMMARY:moved
END:VEVENT
"""

## Two unrelated events, as in any local .ics file
TWO_EVENTS = """BEGIN:VEVENT
UID:first
DTSTART:20260602T100000Z
DTEND:20260602T110000Z
SUMMARY:first
END:VEVENT
BEGIN:VEVENT
UID:second
DTSTART:20260702T100000Z
DTEND:20260702T110000Z
SUMMARY:second
END:VEVENT
"""

FIRST = TWO_EVENTS.split("BEGIN:VEVENT\nUID:second")[0]

WEEKLY = """BEGIN:VEVENT
UID:weekly
DTSTART:20260601T100000Z
DTEND:20260601T110000Z
RRULE:FREQ=WEEKLY;COUNT=3
SUMMARY:weekly
END:VEVENT
"""


def _summaries(cal: Calendar) -> list[str]:
    return [str(e["SUMMARY"]) for e in cal.walk("VEVENT")]


## ---------------------------------------------------------------------
## Bug: filter(split_expanded=True) splits a recurrence set when nothing
## is expanded.  The override ends up in a Calendar without its master.
## ---------------------------------------------------------------------


def test_split_expanded_without_expand_keeps_recurrence_set_together() -> None:
    searcher = Searcher(event=True, start=JUNE_1, end=JUNE_30)
    result = searcher.filter([_cal(MOVED)], split_expanded=True)
    assert len(result) == 1
    assert _summaries(result[0]) == ["daily", "moved"]


## ---------------------------------------------------------------------
## Bug: filter() raises ValueError for a Calendar holding unrelated
## components, which filter_calendar() handles.
## ---------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="filter() refuses a Calendar holding several UIDs")
def test_filter_calendar_with_several_uids() -> None:
    searcher = Searcher(event=True, start=JUNE_1, end=JUNE_30)
    result = searcher.filter([_cal(TWO_EVENTS)])
    assert len(result) == 1
    assert _summaries(result[0]) == ["first"]


@pytest.mark.xfail(strict=True, reason="filter() refuses a Calendar holding several UIDs")
def test_filter_agrees_with_filter_calendar_on_several_uids() -> None:
    searcher = Searcher(event=True, start=JUNE_1, end=JUNE_30)
    from_filter = [s for cal in searcher.filter([_cal(TWO_EVENTS)]) for s in _summaries(cal)]
    filtered_cal = searcher.filter_calendar(_cal(TWO_EVENTS))
    assert filtered_cal is not None
    assert from_filter == _summaries(filtered_cal)


## ---------------------------------------------------------------------
## Bug: the results share calendar-level property objects with the
## input, and the input must never change.
## ---------------------------------------------------------------------


def _cal_with_mutable_property() -> Calendar:
    cal = _cal(MOVED)
    cal.add("categories", ["work", "home"])
    return cal


def _results(cal: Calendar) -> Iterator[tuple[str, Calendar]]:
    searcher = Searcher(event=True, start=JUNE_1, end=JUNE_30)
    filtered = searcher.filter([cal])
    yield "filter", filtered[0]
    filtered_cal = searcher.filter_calendar(cal)
    assert filtered_cal is not None
    yield "filter_calendar", filtered_cal
    sorter = Searcher()
    sorter.add_sort_key("DTSTART")
    yield "sort_calendar", sorter.sort_calendar(cal)


@pytest.mark.xfail(strict=True, reason="results share calendar-level properties with the input")
@pytest.mark.parametrize("method", ["filter", "filter_calendar", "sort_calendar"])
def test_result_does_not_share_calendar_properties(method: str) -> None:
    cal = _cal_with_mutable_property()
    result = dict(_results(cal))[method]
    assert result["CATEGORIES"] is not cal["CATEGORIES"]


@pytest.mark.xfail(strict=True, reason="results share calendar-level properties with the input")
@pytest.mark.parametrize("method", ["filter", "filter_calendar", "sort_calendar"])
def test_editing_the_result_leaves_the_input_alone(method: str) -> None:
    cal = _cal_with_mutable_property()
    before = cal.to_ical()
    result = dict(_results(cal))[method]
    result["CATEGORIES"].cats.append("changed")
    result.subcomponents[0]["SUMMARY"] = "changed"
    result.subcomponents[0].add("COMMENT", "added")
    assert cal.to_ical() == before


## ---------------------------------------------------------------------
## Design: filter_calendar() returns None when nothing matches.  The
## proposal is an empty Calendar with the input's properties and
## VTIMEZONEs, like sort_calendar() and filter() (which returns []).
## ---------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True, reason="filter_calendar() returns None (proposed: an empty Calendar)"
)
def test_filter_calendar_without_match_returns_empty_calendar() -> None:
    searcher = Searcher(event=True)
    searcher.add_property_filter("SUMMARY", "no such summary")
    result = searcher.filter_calendar(_cal(MOVED))
    assert isinstance(result, Calendar)
    assert result.walk("VEVENT") == []
    assert str(result["PRODID"]) == "-//Test//EN"


## ---------------------------------------------------------------------
## Sorting by a property without an ordering (GEO, RRULE) should be
## refused when the sort key is added, with a clear error, rather than
## crash with a bare TypeError inside sort().
## ---------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True, reason="add_sort_key() accepts GEO and RRULE; sort() then raises TypeError"
)
@pytest.mark.parametrize("key", ["GEO", "RRULE"])
def test_sort_key_without_ordering_is_refused_up_front(key: str) -> None:
    with pytest.raises((NotImplementedError, ValueError)):
        Searcher().add_sort_key(key)


## ---------------------------------------------------------------------
## Bug: a time-range search crashes on X- components.
## ---------------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="time-range check raises AttributeError on X- components")
def test_time_range_on_x_component_does_not_crash() -> None:
    cal = _cal("BEGIN:X-FOO\nUID:x\nDTSTART:20260602T100000Z\nEND:X-FOO\n")
    searcher = Searcher(start=JUNE_1, end=JUNE_30)
    searcher.check_component(cal)


## ---------------------------------------------------------------------
## Bug: naive (floating) search bounds are read in the event's time zone
## when expanding, and in the process time zone when checking.
## ---------------------------------------------------------------------


@pytest.fixture
def oslo_process_tz() -> Iterator[None]:
    old = os.environ.get("TZ")
    os.environ["TZ"] = "Europe/Oslo"
    time.tzset()
    try:
        yield
    finally:
        if old is None:
            del os.environ["TZ"]
        else:
            os.environ["TZ"] = old
        time.tzset()


@pytest.mark.xfail(strict=True, reason="naive bounds are read in two time zones when expanding")
def test_naive_bounds_on_recurring_utc_event(oslo_process_tz: None) -> None:
    ## 12:00-14:00Z is 14:00-16:00 in Oslo (summer time); the naive
    ## window 14:30-15:30 is read in the process time zone, so it overlaps.
    cal = _cal(
        "BEGIN:VEVENT\nUID:u\nDTSTART:20260601T120000Z\nDTEND:20260601T140000Z\n"
        "RRULE:FREQ=DAILY;COUNT=3\nEND:VEVENT\n"
    )
    searcher = Searcher(
        event=True, start=datetime(2026, 6, 2, 14, 30), end=datetime(2026, 6, 2, 15, 30)
    )
    assert searcher.check_component(cal)


def test_naive_bounds_on_single_utc_event(oslo_process_tz: None) -> None:
    ## Control: the same window on a non-recurring event.
    cal = _cal(
        "BEGIN:VEVENT\nUID:u\nDTSTART:20260602T120000Z\nDTEND:20260602T140000Z\nEND:VEVENT\n"
    )
    searcher = Searcher(
        event=True, start=datetime(2026, 6, 2, 14, 30), end=datetime(2026, 6, 2, 15, 30)
    )
    assert searcher.check_component(cal)


## ---------------------------------------------------------------------
## Missing operators.  ~ is a regular expression match; < <= > >=
## compare ordered values (integers, dates).
## ---------------------------------------------------------------------


def _priority_event(priority: int) -> Event:
    event = Event()
    event.add("UID", f"p{priority}")
    event.add("SUMMARY", "Team meeting")
    event.add("PRIORITY", priority)
    return event


@pytest.mark.xfail(strict=True, reason="operator ~ not implemented")
def test_regex_operator() -> None:
    searcher = Searcher(event=True)
    searcher.add_property_filter("SUMMARY", r"^Team\s+m", operator="~")
    assert searcher.check_component(_priority_event(1))
    searcher = Searcher(event=True)
    searcher.add_property_filter("SUMMARY", r"^meeting", operator="~")
    assert not searcher.check_component(_priority_event(1))


@pytest.mark.xfail(strict=True, reason="operators < <= > >= not implemented")
@pytest.mark.parametrize(
    ("operator", "value", "matching"),
    [
        ("<", 5, [1, 4]),
        ("<=", 5, [1, 4, 5]),
        (">", 5, [6, 9]),
        (">=", 5, [5, 6, 9]),
    ],
)
def test_comparison_operators_on_priority(operator: str, value: int, matching: list[int]) -> None:
    searcher = Searcher(event=True)
    searcher.add_property_filter("PRIORITY", value, operator=operator)
    found = [p for p in (1, 4, 5, 6, 9) if searcher.check_component(_priority_event(p))]
    assert found == matching


@pytest.mark.xfail(strict=True, reason="operators < <= > >= not implemented")
def test_comparison_operator_on_dtstart() -> None:
    event = Event()
    event.add("UID", "d")
    event.add("DTSTART", datetime(2026, 6, 2, 10, tzinfo=UTC))
    searcher = Searcher(event=True)
    searcher.add_property_filter("DTSTART", datetime(2026, 6, 1, tzinfo=UTC), operator=">")
    assert searcher.check_component(event)


## ---------------------------------------------------------------------
## Coverage gaps (these pass today).
## ---------------------------------------------------------------------


def test_expanded_occurrences_have_their_own_start() -> None:
    ## filter(), split or not, and filter_calendar() must return three
    ## distinct occurrences, not three copies of the master.
    expected = [JUNE_1 + timedelta(hours=10, weeks=n) for n in range(3)]
    searcher = Searcher(event=True, start=JUNE_1, end=JUNE_30, expand=True)
    results = [
        searcher.filter([_cal(WEEKLY)])[0].walk("VEVENT"),
        [cal.walk("VEVENT")[0] for cal in searcher.filter([_cal(WEEKLY)], split_expanded=True)],
        searcher.filter_calendar(_cal(WEEKLY)).walk("VEVENT"),
    ]
    for occurrences in results:
        assert sorted(e.start for e in occurrences) == expected
        assert all("RRULE" not in e for e in occurrences)


@pytest.mark.parametrize("expand", [False, True])
def test_filter_agrees_with_check_component(expand: bool) -> None:
    ## filter() on a list must keep exactly the items check_component() accepts.
    cals = [_cal(MOVED), _cal(WEEKLY), _cal(FIRST)]
    searcher = Searcher(
        event=True,
        start=datetime(2026, 6, 3, 9, tzinfo=UTC),
        end=datetime(2026, 6, 3, 12, tzinfo=UTC),
        expand=expand,
    )
    expected = [i for i, cal in enumerate(cals) if searcher.check_component(cal)]
    assert len(searcher.filter(cals)) == len(expected)


def test_time_range_with_aware_bounds() -> None:
    cal = _cal(FIRST)
    inside = Searcher(event=True, start=datetime(2026, 6, 2, 10, 30, tzinfo=UTC), end=JUNE_30)
    outside = Searcher(event=True, start=datetime(2026, 6, 2, 11, tzinfo=UTC), end=JUNE_30)
    assert inside.check_component(cal)
    assert not outside.check_component(cal)


def test_expand_only_excludes_occurrences_touching_the_bounds() -> None:
    ## expand_only keeps plain overlap semantics: an occurrence ending
    ## exactly at the search start, or starting exactly at the search
    ## end, is not returned.
    cal = _cal(
        "BEGIN:VEVENT\nUID:d\nDTSTART:20260601T100000Z\nDTEND:20260601T110000Z\n"
        "RRULE:FREQ=DAILY;COUNT=5\nEND:VEVENT\n"
    )
    searcher = Searcher(
        event=True,
        start=datetime(2026, 6, 2, 11, tzinfo=UTC),
        end=datetime(2026, 6, 4, 10, tzinfo=UTC),
        expand=True,
    )
    result = searcher.check_component(cal, expand_only=True)
    starts = sorted(e.start for e in result if e.name == "VEVENT")
    assert starts == [datetime(2026, 6, 3, 10, tzinfo=UTC)]


def test_date_bounds_on_recurring_all_day_event() -> None:
    ## A date-bound search over a recurring all-day event: the occurrence
    ## on the first day of the range is found, the one on the end day is not.
    cal = _cal(
        "BEGIN:VEVENT\nUID:a\nDTSTART;VALUE=DATE:20260601\nDTEND;VALUE=DATE:20260602\n"
        "RRULE:FREQ=DAILY;COUNT=10\nEND:VEVENT\n"
    )
    searcher = Searcher(event=True, start=date(2026, 6, 3), end=date(2026, 6, 5), expand=True)
    result = searcher.check_component(cal)
    starts = sorted(e.start for e in result if e.name == "VEVENT")
    assert starts == [date(2026, 6, 3), date(2026, 6, 4)]
