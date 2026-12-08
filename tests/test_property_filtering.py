"""
Automated tests for property filtering functionality.
Tests the _check_property_filters method and property filtering in check_component.
"""

from datetime import datetime, timezone
from typing import Any

import pytest
from icalendar import Calendar, Event, Todo

from icalendar_searcher import Searcher


def test_property_filter_contains_match() -> None:
    """Property filter with 'contains' operator should match substring."""
    event = Event()
    event.add("uid", "123")
    event.add("summary", "Training session")

    searcher = Searcher(event=True)
    searcher.add_property_filter("SUMMARY", "rain", operator="contains")

    result = searcher.check_component(event)
    assert result, "Event with 'Training session' should match 'contains' 'rain'"


def test_property_filter_contains_no_match() -> None:
    """Property filter with 'contains' operator should not match if substring not found."""
    event = Event()
    event.add("uid", "123")
    event.add("summary", "Meeting with team")

    searcher = Searcher(event=True)
    searcher.add_property_filter("SUMMARY", "rain", operator="contains")

    result = searcher.check_component(event)
    assert not result, "Event with 'Meeting with team' should not match 'contains' 'rain'"


## Helper for the next test.  ((property, value), expected_result)
searches = (
    (("DTSTART", "vDDD"), False),
    (("RRULE", "vRecur"), False),
    (("GEO", "vGeo"), False),
    (("PRIORITY", "3"), False),
    (("DTSTART", "5T12"), True),
    (("RRULE", "FREQ=DAILY"), True),
    (("DESCRIPTION", "Alice, Bob"), True),
    (("GEO", "40.423"), True),
    (("PRIORITY", 4), True),
    (("PRIORITY", "4"), True),
)
searches = [(s[0], "contains", s[1]) for s in searches] + [
    (s[0], "!contains", not s[1]) for s in searches
]


@pytest.mark.parametrize("search_term,operator,expectation", searches)
def test_no_repr(search_term: tuple, operator: str, expectation: bool) -> None:
    """At some point property filter with 'contains' operator had various issues with timestamps, ints, GEO-coordinates, RRULE, etc.  This test exposed those issues"""
    event = Event()
    event.add("uid", "123")
    event.add("summary", "Meeting with team")
    event.add("description", "Check up on Alice, Bob and Dave")
    event.add("dtstart", datetime(2026, 6, 5, 12, 0, tzinfo=timezone.utc))
    event.add("rrule", {"freq": "daily"})
    event.add("geo", (40.42366627517874, 27.065104475637085))
    event.add("priority", 4)

    searcher = Searcher(event=True)
    searcher.add_property_filter(*search_term, operator=operator)
    assert bool(searcher.check_component(event)) == expectation

    ## Compounding it with an undef filter
    searcher = Searcher(event=True)
    searcher.add_property_filter(*search_term, operator=operator)
    for non_defined_entity in ("EXDATE", "RDATE", "dtend"):
        searcher.add_property_filter(non_defined_entity, None, operator="undef")
        assert bool(searcher.check_component(event)) == expectation


def test_rrule_and_date() -> None:
    event = Event()
    event.add("uid", "123")
    event.add("summary", "Meeting with team")
    event.add("dtstart", datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc))
    event.add("rrule", {"freq": "daily"})

    searcher = Searcher(
        event=True, start=datetime(2026, 2, 1, 0, 0), end=datetime(2026, 2, 3, 0, 0), expand=True
    )
    searcher.add_property_filter("rrule", {"freq": "daily"})
    hits = searcher.check_component(event)
    ## two full days - two hits for the daily event
    assert len(list(hits)) == 2
    searcher = Searcher(
        event=True,
        start=datetime(2026, 2, 1, 0, 0),
        end=datetime(2026, 2, 3, 0, 0),
        expand=True,
    )
    for non_defined_entity in ("EXDATE", "RDATE", "dtend"):
        searcher.add_property_filter(non_defined_entity, None, operator="undef")
        assert len(list(searcher.check_component(event))) == 2


def test_property_filter_contains_case_insensitive() -> None:
    """Property filter with 'contains' can be case-insensitive with case_sensitive=False."""
    event = Event()
    event.add("uid", "123")
    event.add("summary", "TRAINING SESSION")

    searcher = Searcher(event=True)
    searcher.add_property_filter("SUMMARY", "train", operator="contains", case_sensitive=False)

    result = searcher.check_component(event)
    assert result, "Contains filter with case_sensitive=False should be case-insensitive"


def test_property_filter_contains_missing_property() -> None:
    """Property filter should not match if property is missing."""
    event = Event()
    event.add("uid", "123")
    # No SUMMARY property

    searcher = Searcher(event=True)
    searcher.add_property_filter("SUMMARY", "meeting", operator="contains")

    result = searcher.check_component(event)
    assert not result, "Event without SUMMARY should not match SUMMARY filter"


def test_property_filter_equals_match() -> None:
    """Property filter with '==' operator should match exact value."""
    event = Event()
    event.add("uid", "123")
    event.add("summary", "Team Meeting")

    searcher = Searcher(event=True)
    searcher.add_property_filter("SUMMARY", "Team Meeting", operator="==")

    result = searcher.check_component(event)
    assert result, "Event should match with exact equality"

    searcher = Searcher(event=True)
    searcher.add_property_filter("SUMMARY", "team meeting", operator="==", case_sensitive=False)

    result = searcher.check_component(event)
    assert result, "Event should match with case insensitive equality"


def test_property_filter_equals_no_match() -> None:
    """Property filter with '==' operator should not match different value."""
    event = Event()
    event.add("uid", "123")
    event.add("summary", "Team Meeting")

    searcher = Searcher(event=True)
    searcher.add_property_filter("SUMMARY", "Different Meeting", operator="==")

    result = searcher.check_component(event)
    assert not result, "Event should not match with different value"


def test_property_filter_undef_property_not_defined() -> None:
    """Property filter with 'undef' should match when property is NOT defined."""
    event = Event()
    event.add("uid", "123")
    # No LOCATION property

    searcher = Searcher(event=True)
    searcher.add_property_filter("LOCATION", None, operator="undef")

    result = searcher.check_component(event)
    assert result, "Event without LOCATION should match 'undef' filter"


def test_property_filter_undef_property_is_defined() -> None:
    """Property filter with 'undef' should NOT match when property IS defined."""
    event = Event()
    event.add("uid", "123")
    event.add("location", "Conference Room A")

    searcher = Searcher(event=True)
    searcher.add_property_filter("LOCATION", None, operator="undef")

    result = searcher.check_component(event)
    assert not result, "Event with LOCATION should not match 'undef' filter"


def test_multiple_property_filters_all_match() -> None:
    """Multiple property filters should all need to match (AND logic)."""
    event = Event()
    event.add("uid", "123")
    event.add("summary", "Team Training")
    event.add("location", "Room 101")

    searcher = Searcher(event=True)
    searcher.add_property_filter("SUMMARY", "Training", operator="contains")
    searcher.add_property_filter("LOCATION", "Room", operator="contains")

    result = searcher.check_component(event)
    assert result, "Event should match when all filters match"


def test_multiple_property_filters_one_fails() -> None:
    """If any property filter fails, the component should not match."""
    event = Event()
    event.add("uid", "123")
    event.add("summary", "Team Training")
    event.add("location", "Room 101")

    searcher = Searcher(event=True)
    searcher.add_property_filter("SUMMARY", "train", operator="contains")
    searcher.add_property_filter("LOCATION", "Office", operator="contains")

    result = searcher.check_component(event)
    assert not result, "Event should not match when any filter fails"


def test_property_filter_on_todo() -> None:
    """Property filters should work on VTODO components."""
    task = Todo()
    task.add("uid", "123")
    task.add("summary", "Fix the bug")

    searcher = Searcher(todo=True)
    searcher.add_property_filter("SUMMARY", "bug", operator="contains")

    result = searcher.check_component(task)
    assert result, "Todo with 'Fix the bug' should match 'contains' 'bug'"


def test_property_filter_with_status() -> None:
    """Property filter should work with STATUS property."""
    task = Todo()
    task.add("uid", "123")
    task.add("status", "NEEDS-ACTION")

    searcher = Searcher(todo=True, include_completed=True)
    searcher.add_property_filter("STATUS", "NEEDS-ACTION", operator="==")

    result = searcher.check_component(task)
    assert result, "Todo with STATUS=NEEDS-ACTION should match equality filter"


def test_property_filter_combined_with_component_type() -> None:
    """Property filter should work together with component type filtering."""
    # Create a todo
    task = Todo()
    task.add("uid", "123")
    task.add("summary", "Important task")

    # Create an event
    event = Event()
    event.add("uid", "456")
    event.add("summary", "Important meeting")

    # Filter for todos with "task" in summary
    searcher = Searcher(todo=True)
    searcher.add_property_filter("SUMMARY", "task", operator="contains")

    assert searcher.check_component(task), "Todo with 'task' should match"
    assert not searcher.check_component(event), "Event should be filtered out by component type"


def test_check_property_filters_directly() -> None:
    """Test _check_property_filters method directly."""
    event = Event()
    event.add("uid", "123")
    event.add("summary", "Test Event")

    searcher = Searcher()
    searcher.add_property_filter("SUMMARY", "Test", operator="contains")

    # Test the internal method directly
    assert searcher._check_property_filters(event), "Should match with 'contains' filter"


def test_check_property_filters_no_filters() -> None:
    """_check_property_filters should return True when no filters are set."""
    event = Event()
    event.add("uid", "123")

    searcher = Searcher()

    # No filters added
    assert searcher._check_property_filters(event), "Should match when no filters set"


## A daily event, containing one overridden occurrence with moved DTSTART.
OVERRIDDEN_SERIES = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//PyCal//icalendar//EN
BEGIN:VEVENT
UID:overridden-series
DTSTAMP:20260101T000000Z
DTSTART:20260501T100000Z
DTEND:20260501T110000Z
RRULE:FREQ=DAILY
SUMMARY:Daily standup
END:VEVENT
BEGIN:VEVENT
UID:overridden-series
DTSTAMP:20260101T000000Z
RECURRENCE-ID:20260601T100000Z
DTSTART:20260601T150000Z
DTEND:20260601T160000Z
SUMMARY:Daily standup (moved)
END:VEVENT
END:VCALENDAR
"""


@pytest.mark.parametrize("expand", [True, False])
def test_rrule_filter_rejects_override_of_rejected_series(expand: bool) -> None:
    """Exposing a bug introduced in the RRULE-filter some few commits ago - the base/master component did not match the RRULE-filter, but the instances would still be reported as findings"""
    event = Calendar.from_ical(OVERRIDDEN_SERIES)
    searcher = Searcher(
        event=True,
        start=datetime(2026, 6, 1, tzinfo=timezone.utc),
        end=datetime(2026, 6, 3, tzinfo=timezone.utc),
        expand=expand,
    )
    searcher.add_property_filter("RRULE", {"freq": "weekly"}, operator="==")
    result = searcher.check_component(event)
    assert not result or not list(result)


def test_all_occurrences_exdated_without_range() -> None:
    """This is a tricky corner case: the event is basically empty.  EXDATE is used on all the possible occurrences.  It should not pass any filters, as there are no occurrences."""
    event = Event()
    event.add("uid", "all-exdated")
    event.add("dtstart", datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc))
    event.add("rrule", {"freq": "daily", "count": 1})
    event.add("exdate", datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc))
    searcher = Searcher(event=True)
    assert not searcher.check_component(event)


def test_override_matches_rrule_and_summary_filter() -> None:
    """Exposing yet some more review findings from Claude on corner
    cases not being correctly filtered.

    A search filter on RRULE (matching the master) and a SUMMARY
    (matches the overriden occurrence).  This should yield matches.
    When the test was introduced it would only pass the filter if
    either a search range or `expand` was requested.

    """
    ## All those search objects should find the occurrence
    no_range_no_expand = Searcher(event=True)
    no_range_expand = Searcher(event=True, expand=True)
    range_no_expand = Searcher(
        event=True,
        start=datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc),
        end=datetime(2026, 6, 3, 8, 0, tzinfo=timezone.utc),
    )
    range_expand = Searcher(
        event=True,
        start=datetime(2026, 6, 1, 8, 0, tzinfo=timezone.utc),
        end=datetime(2026, 6, 3, 8, 0, tzinfo=timezone.utc),
        expand=True,
    )

    ## This one should not find the occurrence
    range_not_including_overridden_occurrence = Searcher(
        event=True,
        start=datetime(2026, 6, 2, 8, 0, tzinfo=timezone.utc),
        end=datetime(2026, 6, 5, 8, 0, tzinfo=timezone.utc),
        expand=True,
    )

    ## Add property filters to the searchers
    for searcher in (
        no_range_no_expand,
        no_range_expand,
        range_no_expand,
        range_expand,
        range_not_including_overridden_occurrence,
    ):
        searcher.add_property_filter("SUMMARY", "moved")
        searcher.add_property_filter("RRULE", "DAILY")

    ## Assert occurrence found
    for searcher in (no_range_no_expand, no_range_expand, range_no_expand, range_expand):
        result = searcher.check_component(Calendar.from_ical(OVERRIDDEN_SERIES))
        assert result
        summaries = [str(x["SUMMARY"]) for x in result]
        assert "Daily standup (moved)" in summaries

    ## Assert occurrence not found
    for searcher in (range_not_including_overridden_occurrence,):
        result = searcher.check_component(Calendar.from_ical(OVERRIDDEN_SERIES))
        assert not result


## I'm sure this can still be optimized for better readability
## P1 - should match contains and ==, should not match !contains and !=
P1 = (4, "4")
## P2 - should match ==, should not match !=
P2 = ("+4", "+04", "04")
## P3 - should match !contains and !=, should not match contains and ==
P3 = ("5", 5)
## P4 - should match !=, should not match ==
P4 = ("+5", "+05", "05")
PRIORITY_FILTERS = [
    *[(op, val, True) for op in ("==", "contains") for val in P1],
    *[(op, val, False) for op in ("!=", "!contains") for val in P1],
    *[("==", val, True) for val in P2],
    *[("!=", val, False) for val in P2],
    *[(op, val, False) for op in ("==", "contains") for val in P3],
    *[(op, val, True) for op in ("!=", "!contains") for val in P3],
    *[("==", val, False) for val in P4],
    *[("!=", val, True) for val in P4],
]


@pytest.mark.parametrize("operator, needle, expect_match", PRIORITY_FILTERS)
def test_priority(operator: str, needle: Any, expect_match: bool) -> None:
    """Int props: test weird input, raw integer, contains vs eq

    Claude found a corner case, if setting ``event['PRIORITY'] = 4``,
    then ``priority contains 4`` would raise an AttributeError.  I
    also found that we were missing testing on ints vs strings and on
    "weird ints" (never to be found in real icalendar data, but still
    valid), so I decided to add tests for this too.

    Arguably, one is not supposed to do ``event['PRIORITY'] = 4`` - but in
    practice it works fine most places, so better that it passes through
    the searcher too.

    (terminology: needle in a haystack corresponds to search_term in a
    pile of calendaring events)

    """
    searcher = Searcher(event=True)
    searcher.add_property_filter("PRIORITY", needle, operator=operator)

    event = Event().new()

    ## This passed when the test was written.  An object of type
    ## icalendar.pop.integer.vInt would be created.
    event.add("priority", 4)
    assert bool(searcher.check_component(event)) == expect_match

    ## This failed when the test was written.  According to issue
    ## https://github.com/PyCalendar/icalendar/issues/124 this is wrong
    ## usage of the icalendar library, but still, it was trivial to fix.
    event["PRIORITY"] = 4
    assert bool(searcher.check_component(event)) == expect_match
