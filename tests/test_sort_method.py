"""Tests for the Searcher.sort() method.

Tests that the sort() method correctly sorts different types of inputs:
- List of Calendar objects
- List of Component objects (Event, Todo, Journal)
- List of CalendarObjectResource objects (caldav)
"""

import logging
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from icalendar import Calendar, Event, FreeBusy, Timezone, Todo

from icalendar_searcher import Searcher, UnusableCalendarData


def test_sort_returns_new_list() -> None:
    """Test that sort() returns a new list, not modifying the original."""
    event1 = Event()
    event1.add("uid", "1")
    event1.add("summary", "Event 1")
    event1.add("dtstart", datetime(2025, 1, 3))

    event2 = Event()
    event2.add("uid", "2")
    event2.add("summary", "Event 2")
    event2.add("dtstart", datetime(2025, 1, 1))

    events = [event1, event2]
    original_order = events.copy()

    searcher = Searcher()
    searcher.add_sort_key("DTSTART")
    sorted_events = searcher.sort(events)

    # Original list should be unchanged
    assert events == original_order
    assert events[0] is event1
    assert events[1] is event2

    # Sorted list should be different
    assert sorted_events != events
    assert sorted_events[0] is event2  # Earlier date first
    assert sorted_events[1] is event1


def test_sort_with_no_sort_keys_returns_copy() -> None:
    """Test that sort() without sort keys returns a copy of the input."""
    event1 = Event()
    event1.add("uid", "1")
    event1.add("summary", "Event 1")

    event2 = Event()
    event2.add("uid", "2")
    event2.add("summary", "Event 2")

    events = [event1, event2]

    searcher = Searcher()
    # No sort keys added
    result = searcher.sort(events)

    # Should be a copy, not the same list
    assert result is not events
    assert result == events
    assert len(result) == 2


def test_sort_generator_without_keys_preserves_order() -> None:
    events = [Event(UID="second"), Event(UID="first")]
    result = Searcher().sort(event for event in events)
    assert result == events


def test_sort_respects_overridden_sorting_value() -> None:
    calls = []

    class ByUID(Searcher):
        def sorting_value(self, resource: SimpleNamespace | Todo) -> tuple:
            calls.append(resource)
            default_key = super().sorting_value(resource)
            task = (
                resource.icalendar_instance if isinstance(resource, SimpleNamespace) else resource
            )
            return (str(task["UID"]), *default_key)

    a, b = Todo(UID="A", PRIORITY=2), Todo(UID="B", PRIORITY=1)
    wrapped_a, wrapped_b = (
        SimpleNamespace(icalendar_instance=a),
        SimpleNamespace(icalendar_instance=b),
    )
    searcher = ByUID()
    searcher.add_sort_key("PRIORITY")
    no_data = SimpleNamespace(icalendar_instance=None)
    assert searcher.sort([wrapped_b, no_data, wrapped_a]) == [wrapped_a, wrapped_b, no_data]
    assert calls == [wrapped_b, no_data, wrapped_a]

    calendar = Calendar()
    calendar.add_component(b)
    calendar.add_component(a)
    assert searcher.sort_calendar(calendar).subcomponents == [a, b]


def test_custom_url_key_sorts_resources_without_reading_calendar(
    caplog: pytest.LogCaptureFixture,
) -> None:
    reads = []

    class Resource:
        def __init__(self, url: str) -> None:
            self.url = url

        @property
        def icalendar_instance(self) -> Calendar:
            reads.append(self.url)
            if self.url == "a.ics":
                raise ValueError("invalid DUE")
            calendar = Calendar()
            calendar.add_component(Todo(UID="B"))
            return calendar

    class ByURL(Searcher):
        def sorting_value(self, resource: Resource) -> tuple:
            return (resource.url,)

    a, b = Resource("a.ics"), Resource("b.ics")
    searcher = ByURL()
    searcher.add_sort_key("DUE")
    with caplog.at_level(logging.DEBUG, logger="icalendar_searcher.searcher"):
        assert searcher.sort([b, a]) == [a, b]
    assert reads == []
    assert not caplog.records


def test_sort_propagates_custom_key_error_for_valid_resource() -> None:
    error = ValueError("invalid custom key")

    class BrokenKey(Searcher):
        def sorting_value(self, resource: Todo) -> tuple:
            raise error

    searcher = BrokenKey()
    searcher.add_sort_key("DUE")
    with pytest.raises(ValueError) as caught:
        searcher.sort([Todo(UID="A")])
    assert caught.value is error


def test_sort_preserves_custom_key_error_on_plain_object() -> None:
    error = TypeError("key broke")

    class BrokenKey(Searcher):
        def sorting_value(self, resource: object) -> tuple:
            raise error

    searcher = BrokenKey()
    searcher.add_sort_key("DUE")
    with pytest.raises(TypeError) as caught:
        searcher.sort([object()])
    assert caught.value is error


def test_sort_propagates_parse_error_when_custom_key_reads_calendar_directly(
    caplog: pytest.LogCaptureFixture,
) -> None:
    parse_error = ValueError("invalid DUE")
    reads = []

    class Resource:
        @property
        def icalendar_instance(self) -> Calendar:
            reads.append(self)
            raise parse_error

    class BySummary(Searcher):
        def sorting_value(self, resource: Resource) -> tuple:
            return (resource.icalendar_instance.subcomponents[0]["SUMMARY"],)

    resource = Resource()
    searcher = BySummary()
    searcher.add_sort_key("SUMMARY")
    with pytest.raises(ValueError) as caught:
        searcher.sort([resource])
    assert caught.value is parse_error
    assert reads == [resource]
    assert not caplog.records


def test_sort_components_event() -> None:
    """Test sorting a list of Event components."""
    event1 = Event()
    event1.add("uid", "1")
    event1.add("summary", "Zebra")
    event1.add("dtstart", datetime(2025, 1, 1))

    event2 = Event()
    event2.add("uid", "2")
    event2.add("summary", "Apple")
    event2.add("dtstart", datetime(2025, 1, 1))

    event3 = Event()
    event3.add("uid", "3")
    event3.add("summary", "Banana")
    event3.add("dtstart", datetime(2025, 1, 1))

    events = [event1, event2, event3]

    searcher = Searcher()
    searcher.add_sort_key("SUMMARY")
    sorted_events = searcher.sort(events)

    assert len(sorted_events) == 3
    assert sorted_events[0]["SUMMARY"] == "Apple"
    assert sorted_events[1]["SUMMARY"] == "Banana"
    assert sorted_events[2]["SUMMARY"] == "Zebra"


def test_sort_respects_replacement_on_searcher_class() -> None:
    def by_uid(self: Searcher, task: Todo) -> tuple:
        return (str(task["UID"]),)

    a, b = Todo(UID="A", PRIORITY=2), Todo(UID="B", PRIORITY=1)
    calendar = Calendar()
    calendar.add_component(b)
    calendar.add_component(a)
    searcher = Searcher()
    searcher.add_sort_key("PRIORITY")
    with patch.object(Searcher, "sorting_value", by_uid):
        assert searcher.sort([b, a]) == [a, b]
        assert searcher.sort_calendar(calendar).subcomponents == [a, b]


@pytest.mark.parametrize(
    "bad_due",
    ["DUE;VALUE=DATE:2007-05-02", "DUE:garbage", "DUE:2007 NOV 17", "DUE;VALUE=DATE:2007 11 17"],
)
def test_sort_keeps_resource_with_malformed_due_last(bad_due: str) -> None:
    class Resource:
        def __init__(self, uid: str, due_line: str) -> None:
            self.data = (
                "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
                f"BEGIN:VTODO\r\nUID:{uid}\r\nDTSTAMP:20070501T000000Z\r\n"
                f"{due_line}\r\nEND:VTODO\r\nEND:VCALENDAR\r\n"
            )

        @property
        def icalendar_instance(self) -> Calendar:
            return Calendar.from_ical(self.data)

    late = Resource("late", "DUE;VALUE=DATE:20070503")
    bad = Resource("bad", bad_due)
    early = Resource("early", "DUE;VALUE=DATE:20070501")
    with pytest.raises(ValueError):
        _ = bad.icalendar_instance

    searcher = Searcher()
    searcher.add_sort_key("DUE")
    assert searcher.sort([late, bad, early]) == [early, late, bad]


@pytest.mark.parametrize("reverse_due", [False, True])
def test_sort_keeps_unparseable_resources_last(
    reverse_due: bool, caplog: pytest.LogCaptureFixture
) -> None:
    class UnparseableResource:
        @property
        def icalendar_instance(self) -> Calendar:
            raise ValueError("invalid DUE")

    def todo(day: int, priority: int) -> Todo:
        task = Todo()
        task.add("due", datetime(2025, 1, day))
        task.add("priority", priority)
        return task

    early, late_low, late_high = todo(1, 1), todo(2, 9), todo(2, 1)
    bad1, bad2 = UnparseableResource(), UnparseableResource()
    tasks = [bad1, late_low, early, bad2, late_high]
    searcher = Searcher()
    assert searcher.sort(tasks) == tasks

    searcher.add_sort_key("DUE", reversed=reverse_due)
    searcher.add_sort_key("PRIORITY")
    with caplog.at_level(logging.WARNING, logger="icalendar_searcher.searcher"):
        result = searcher.sort(tasks)
    assert caplog.messages == ["Resources placed last due to unusable calendar data: 2"]
    caplog.clear()

    valid = [late_high, late_low, early] if reverse_due else [early, late_high, late_low]
    assert searcher.sort([late_low, early, late_high]) == valid
    assert not caplog.records
    assert result == [*valid, bad1, bad2]
    assert searcher.sort([bad2, bad1]) == [bad2, bad1]
    assert caplog.messages == ["Resources placed last due to unusable calendar data: 2"]
    with pytest.raises(ValueError, match="invalid DUE"):
        _ = result[-1].icalendar_instance


@pytest.mark.parametrize("reverse_due", [False, True])
@pytest.mark.parametrize("missing_data", [False, True], ids=["timezone-only", "no-data"])
def test_sort_warns_for_resource_without_sortable_component(
    reverse_due: bool, missing_data: bool, caplog: pytest.LogCaptureFixture
) -> None:
    early, late = Todo(), Todo()
    early.add("due", datetime(2025, 1, 1))
    late.add("due", datetime(2025, 1, 2))
    mixed = Calendar()
    mixed.add_component(Timezone())
    mixed.add_component(early)
    timezone_only = Calendar()
    timezone_only.add_component(Timezone())
    if missing_data:
        identifier = "/calendar/missing.ics"
        resource = SimpleNamespace(icalendar_instance=None, url=identifier)
    else:
        identifier = "timezone-only-calendar"
        timezone_only.add("uid", identifier)
        resource = timezone_only

    searcher = Searcher()
    searcher.add_sort_key("DUE", reversed=reverse_due)
    with caplog.at_level(logging.DEBUG, logger="icalendar_searcher.searcher"):
        result = searcher.sort([resource, late, mixed])

    assert result[:-1] == ([late, mixed] if reverse_due else [mixed, late])
    assert result[-1] is resource
    reason = "no calendar data" if missing_data else "no non-timezone component"
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("DEBUG", f"Sorting resource {identifier} last: {reason}"),
        ("WARNING", "Resources placed last due to unusable calendar data: 1"),
    ]


@pytest.mark.parametrize(
    ("url", "label"),
    [
        (
            "https://user:password@[::1]:8443/calendar/bad.ics?token=secret#private",
            "https://[::1]:8443/calendar/bad.ics",
        ),
        ("calendar/bad.ics?token=secret#private", "calendar/bad.ics"),
        ("?token=secret", "<unknown>"),
        ("https:/calendar/bad.ics", "<unknown>"),
    ],
)
def test_sort_omits_credentials_query_and_fragment_from_debug_url(
    url: str, label: str, caplog: pytest.LogCaptureFixture
) -> None:
    resource = SimpleNamespace(icalendar_instance=None, url=url)
    searcher = Searcher()
    searcher.add_sort_key("DUE")
    with caplog.at_level(logging.DEBUG, logger="icalendar_searcher.searcher"):
        assert searcher.sort([resource])[0] is resource
    assert resource.url == url
    assert caplog.messages == [
        f"Sorting resource {label} last: no calendar data",
        "Resources placed last due to unusable calendar data: 1",
    ]


def test_sort_keeps_resource_when_debug_identifier_fails(caplog: pytest.LogCaptureFixture) -> None:
    class Resource:
        icalendar_instance = None

        @property
        def url(self) -> str:
            raise RuntimeError("URL unavailable")

    bad, valid = Resource(), Todo()
    searcher = Searcher()
    searcher.add_sort_key("DUE")
    with caplog.at_level(logging.DEBUG, logger="icalendar_searcher.searcher"):
        assert searcher.sort([bad, valid]) == [valid, bad]
    assert caplog.messages == [
        "Sorting resource <unknown> last: no calendar data",
        "Resources placed last due to unusable calendar data: 1",
    ]


def test_sorting_value_preserves_resource_parse_error() -> None:
    parse_error = ValueError("invalid DUE")

    class UnparseableResource:
        @property
        def icalendar_instance(self) -> Calendar:
            raise parse_error

    searcher = Searcher()
    searcher.add_sort_key("DUE")
    with pytest.raises(UnusableCalendarData) as caught:
        searcher.sorting_value(UnparseableResource())
    assert caught.value.__cause__ is parse_error


def test_sort_propagates_attribute_error_from_resource(caplog: pytest.LogCaptureFixture) -> None:
    backend_error = AttributeError("uninitialized parser backend")

    class Resource:
        @property
        def icalendar_instance(self) -> Calendar:
            raise backend_error

    searcher = Searcher()
    searcher.add_sort_key("DUE")
    with pytest.raises(AttributeError) as caught:
        searcher.sort([Resource()])
    assert caught.value is backend_error
    assert not caplog.records


@pytest.mark.parametrize("kind", ["timezone-only", "empty-calendar", "no-data"])
def test_sorting_value_errors_for_resources_without_a_component(kind: str) -> None:
    searcher = Searcher()
    searcher.add_sort_key("DUE")
    calendar = Calendar()
    if kind == "timezone-only":
        calendar.add_component(Timezone())
    resource = SimpleNamespace(icalendar_instance=None if kind == "no-data" else calendar)
    with pytest.raises(UnusableCalendarData):
        searcher.sorting_value(resource)


def test_sort_propagates_errors_reading_a_key_from_a_parsed_component() -> None:
    task = Todo()
    searcher = Searcher()
    searcher.add_sort_key("PRIORITY")
    with patch.object(task, "get", side_effect=ValueError("invalid priority")):
        with pytest.raises(ValueError, match="invalid priority"):
            searcher.sort([task])


def test_sort_components_todo() -> None:
    """Test sorting a list of Todo components."""
    todo1 = Todo()
    todo1.add("uid", "1")
    todo1.add("summary", "Task C")
    todo1.add("priority", 5)

    todo2 = Todo()
    todo2.add("uid", "2")
    todo2.add("summary", "Task A")
    todo2.add("priority", 1)

    todo3 = Todo()
    todo3.add("uid", "3")
    todo3.add("summary", "Task B")
    todo3.add("priority", 3)

    todos = [todo1, todo2, todo3]

    searcher = Searcher()
    searcher.add_sort_key("PRIORITY")
    sorted_todos = searcher.sort(todos)

    assert len(sorted_todos) == 3
    assert sorted_todos[0]["PRIORITY"] == 1
    assert sorted_todos[1]["PRIORITY"] == 3
    assert sorted_todos[2]["PRIORITY"] == 5


def test_sort_calendars() -> None:
    """Test sorting a list of Calendar objects (each containing one event)."""
    cal1 = Calendar()
    event1 = Event()
    event1.add("uid", "1")
    event1.add("summary", "Event C")
    event1.add("dtstart", datetime(2025, 1, 3))
    cal1.add_component(event1)

    cal2 = Calendar()
    event2 = Event()
    event2.add("uid", "2")
    event2.add("summary", "Event A")
    event2.add("dtstart", datetime(2025, 1, 1))
    cal2.add_component(event2)

    cal3 = Calendar()
    event3 = Event()
    event3.add("uid", "3")
    event3.add("summary", "Event B")
    event3.add("dtstart", datetime(2025, 1, 2))
    cal3.add_component(event3)

    calendars = [cal1, cal2, cal3]

    searcher = Searcher()
    searcher.add_sort_key("DTSTART")
    sorted_calendars = searcher.sort(calendars)

    assert len(sorted_calendars) == 3
    # Extract events from calendars to check order
    events = [cal.walk("VEVENT")[0] for cal in sorted_calendars]
    assert events[0]["DTSTART"].dt == datetime(2025, 1, 1)
    assert events[1]["DTSTART"].dt == datetime(2025, 1, 2)
    assert events[2]["DTSTART"].dt == datetime(2025, 1, 3)


def test_sort_multiple_keys() -> None:
    """Test sorting with multiple sort keys."""
    event1 = Event()
    event1.add("uid", "1")
    event1.add("summary", "Meeting")
    event1.add("dtstart", datetime(2025, 1, 2))

    event2 = Event()
    event2.add("uid", "2")
    event2.add("summary", "Meeting")
    event2.add("dtstart", datetime(2025, 1, 1))

    event3 = Event()
    event3.add("uid", "3")
    event3.add("summary", "Conference")
    event3.add("dtstart", datetime(2025, 1, 3))

    events = [event1, event2, event3]

    searcher = Searcher()
    # Sort by SUMMARY first, then by DTSTART
    searcher.add_sort_key("SUMMARY")
    searcher.add_sort_key("DTSTART")
    sorted_events = searcher.sort(events)

    assert len(sorted_events) == 3
    # Conference comes first alphabetically
    assert sorted_events[0]["SUMMARY"] == "Conference"
    # Both Meetings, but earlier date first
    assert sorted_events[1]["SUMMARY"] == "Meeting"
    assert sorted_events[1]["DTSTART"].dt == datetime(2025, 1, 1)
    assert sorted_events[2]["SUMMARY"] == "Meeting"
    assert sorted_events[2]["DTSTART"].dt == datetime(2025, 1, 2)


def test_sort_case_insensitive() -> None:
    """Test sorting with case-insensitive collation."""
    event1 = Event()
    event1.add("uid", "1")
    event1.add("summary", "zebra")

    event2 = Event()
    event2.add("uid", "2")
    event2.add("summary", "Apple")

    event3 = Event()
    event3.add("uid", "3")
    event3.add("summary", "Banana")

    events = [event1, event2, event3]

    searcher = Searcher()
    searcher.add_sort_key("SUMMARY", case_sensitive=False)
    sorted_events = searcher.sort(events)

    assert len(sorted_events) == 3
    # Case-insensitive sort: Apple, Banana, zebra
    assert sorted_events[0]["SUMMARY"] == "Apple"
    assert sorted_events[1]["SUMMARY"] == "Banana"
    assert sorted_events[2]["SUMMARY"] == "zebra"


def test_sort_reversed() -> None:
    """Test sorting in reverse order."""
    event1 = Event()
    event1.add("uid", "1")
    event1.add("summary", "Event")
    event1.add("dtstart", datetime(2025, 1, 1))

    event2 = Event()
    event2.add("uid", "2")
    event2.add("summary", "Event")
    event2.add("dtstart", datetime(2025, 1, 2))

    event3 = Event()
    event3.add("uid", "3")
    event3.add("summary", "Event")
    event3.add("dtstart", datetime(2025, 1, 3))

    events = [event1, event2, event3]

    searcher = Searcher()
    searcher.add_sort_key("DTSTART", reversed=True)
    sorted_events = searcher.sort(events)

    assert len(sorted_events) == 3
    # Reversed order: latest first
    assert sorted_events[0]["DTSTART"].dt == datetime(2025, 1, 3)
    assert sorted_events[1]["DTSTART"].dt == datetime(2025, 1, 2)
    assert sorted_events[2]["DTSTART"].dt == datetime(2025, 1, 1)


def test_sort_calendar_basic() -> None:
    """Test sorting subcomponents within a Calendar object."""
    cal = Calendar()
    cal.add("prodid", "-//Test//Test//EN")
    cal.add("version", "2.0")

    event1 = Event()
    event1.add("uid", "1")
    event1.add("summary", "Event C")
    event1.add("dtstart", datetime(2025, 1, 3))

    event2 = Event()
    event2.add("uid", "2")
    event2.add("summary", "Event A")
    event2.add("dtstart", datetime(2025, 1, 1))

    event3 = Event()
    event3.add("uid", "3")
    event3.add("summary", "Event B")
    event3.add("dtstart", datetime(2025, 1, 2))

    cal.add_component(event1)
    cal.add_component(event2)
    cal.add_component(event3)

    searcher = Searcher()
    searcher.add_sort_key("DTSTART")
    sorted_cal = searcher.sort_calendar(cal)

    # Original calendar should be unchanged
    original_events = cal.walk("VEVENT")
    assert len(original_events) == 3
    assert original_events[0]["DTSTART"].dt == datetime(2025, 1, 3)

    # Sorted calendar should have events in order
    sorted_events = sorted_cal.walk("VEVENT")
    assert len(sorted_events) == 3
    assert sorted_events[0]["DTSTART"].dt == datetime(2025, 1, 1)
    assert sorted_events[1]["DTSTART"].dt == datetime(2025, 1, 2)
    assert sorted_events[2]["DTSTART"].dt == datetime(2025, 1, 3)

    # Calendar properties should be preserved
    assert sorted_cal["PRODID"] == "-//Test//Test//EN"
    assert sorted_cal["VERSION"] == "2.0"


def test_sort_calendar_preserves_timezones() -> None:
    """Test that sort_calendar preserves VTIMEZONE components."""
    from icalendar import Timezone

    cal = Calendar()
    cal.add("prodid", "-//Test//Test//EN")
    cal.add("version", "2.0")

    # Add timezone
    tz = Timezone()
    tz.add("tzid", "America/New_York")
    cal.add_component(tz)

    # Add events
    event1 = Event()
    event1.add("uid", "1")
    event1.add("summary", "Event B")
    event1.add("dtstart", datetime(2025, 1, 2))

    event2 = Event()
    event2.add("uid", "2")
    event2.add("summary", "Event A")
    event2.add("dtstart", datetime(2025, 1, 1))

    cal.add_component(event1)
    cal.add_component(event2)

    searcher = Searcher()
    searcher.add_sort_key("DTSTART")
    sorted_cal = searcher.sort_calendar(cal)

    # Check timezone is preserved
    timezones = sorted_cal.walk("VTIMEZONE")
    assert len(timezones) == 1
    assert timezones[0]["TZID"] == "America/New_York"

    # Check events are sorted
    sorted_events = sorted_cal.walk("VEVENT")
    assert len(sorted_events) == 2
    assert sorted_events[0]["DTSTART"].dt == datetime(2025, 1, 1)
    assert sorted_events[1]["DTSTART"].dt == datetime(2025, 1, 2)


def test_sort_calendar_mixed_component_types() -> None:
    """Test sorting a Calendar with mixed component types (events, todos)."""
    cal = Calendar()
    cal.add("prodid", "-//Test//Test//EN")
    cal.add("version", "2.0")

    event1 = Event()
    event1.add("uid", "1")
    event1.add("summary", "Event")
    event1.add("dtstart", datetime(2025, 1, 3))

    todo1 = Todo()
    todo1.add("uid", "2")
    todo1.add("summary", "Task")
    todo1.add("dtstart", datetime(2025, 1, 1))

    event2 = Event()
    event2.add("uid", "3")
    event2.add("summary", "Event")
    event2.add("dtstart", datetime(2025, 1, 2))

    cal.add_component(event1)
    cal.add_component(todo1)
    cal.add_component(event2)

    searcher = Searcher()
    searcher.add_sort_key("DTSTART")
    sorted_cal = searcher.sort_calendar(cal)

    # All components should be sorted by DTSTART
    all_components = [comp for comp in sorted_cal.subcomponents]
    # Skip timezone if any
    non_tz = [c for c in all_components if c.name != "VTIMEZONE"]

    assert len(non_tz) == 3
    assert non_tz[0]["DTSTART"].dt == datetime(2025, 1, 1)  # Todo
    assert non_tz[1]["DTSTART"].dt == datetime(2025, 1, 2)  # Event
    assert non_tz[2]["DTSTART"].dt == datetime(2025, 1, 3)  # Event


@pytest.mark.parametrize("key", ["SUMMARY", "DTSTART", "STATUS", "UID"])
def test_sort_calendar_other_component_types(key: str) -> None:
    """VFREEBUSY and X- components are sorted like any other component."""
    cal = Calendar.from_ical(
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//Test//EN\r\n"
        "BEGIN:VFREEBUSY\r\nUID:3\r\nSUMMARY:c\r\nSTATUS:c\r\n"
        "DTSTART:20250103T100000\r\nDTEND:20250103T110000\r\nEND:VFREEBUSY\r\n"
        "BEGIN:X-FOO\r\nUID:1\r\nSUMMARY:a\r\nSTATUS:a\r\n"
        "DTSTART:20250101T100000\r\nEND:X-FOO\r\n"
        "BEGIN:VEVENT\r\nUID:2\r\nSUMMARY:b\r\nSTATUS:b\r\n"
        "DTSTART:20250102T100000\r\nEND:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    searcher = Searcher()
    searcher.add_sort_key(key)
    sorted_cal = searcher.sort_calendar(cal)
    assert [str(c["UID"]) for c in sorted_cal.subcomponents] == ["1", "2", "3"]


def test_sort_vfreebusy_without_the_sort_key() -> None:
    """A VFREEBUSY without DTSTART gets the default instead of a KeyError."""
    busy = FreeBusy()
    busy.add("uid", "2")
    event = Event()
    event.add("uid", "1")
    event.add("dtstart", datetime(2025, 1, 1))
    searcher = Searcher()
    searcher.add_sort_key("DTSTART")
    assert [str(c["UID"]) for c in searcher.sort([event, busy])] == ["2", "1"]


def test_sort_calendar_no_sort_keys() -> None:
    """Test that sort_calendar returns a copy when no sort keys configured."""
    cal = Calendar()
    cal.add("prodid", "-//Test//Test//EN")

    event = Event()
    event.add("uid", "1")
    event.add("summary", "Event")
    cal.add_component(event)

    searcher = Searcher()
    # No sort keys added
    result = searcher.sort_calendar(cal)

    # Should be a different object (copy)
    assert result is not cal
    # Should have same content
    assert len(result.subcomponents) == len(cal.subcomponents)
    assert result["PRODID"] == cal["PRODID"]
