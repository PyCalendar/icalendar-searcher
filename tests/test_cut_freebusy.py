"""
Tests for cut_freebusy(), the part of a VFREEBUSY within a time range.

Ref: https://github.com/python-caldav/caldav/issues/884
"""

import struct
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import icalendar
import pytest
from dateutil.tz import tzoffset
from icalendar import Calendar, Component, Event, FreeBusy
from icalendar.prop import vPeriod
from icalendar.timezone import tzp

from icalendar_searcher import cut_freebusy, freebusy

UTC = timezone.utc
START = datetime(2026, 10, 12, 10, tzinfo=UTC)
END = datetime(2026, 10, 13, 2, tzinfo=UTC)
RANGE = ["DTSTART:20261012T100000Z", "DTEND:20261013T020000Z"]
TIMES = "DTSTART:20261011T100000Z\nDTEND:20261014T020000Z"


def _freebusy(lines: str, times: str = TIMES, calendar_lines: str = "") -> Component:
    ical = (
        f"BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Example//EN\n{calendar_lines}"
        f"BEGIN:VFREEBUSY\nDTSTAMP:20261001T000000Z\n{times}\n{lines}\n"
        "END:VFREEBUSY\nEND:VCALENDAR\n"
    )
    [component] = Calendar.from_ical(ical.replace("\n\n", "\n")).walk("VFREEBUSY")
    return component


def _lines(component: Component, *names: str) -> list[str]:
    """The component's lines, or those of the given properties, in order"""
    return [
        str(line)
        for line in component.content_lines()
        if line
        and not line.startswith(("BEGIN:", "END:", "DTSTAMP"))
        and (not names or line.startswith(names))
    ]


def _cut(lines: str, times: str = TIMES) -> list[str]:
    return _lines(cut_freebusy(_freebusy(lines, times), START, END), "FREEBUSY")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param("20261012T110000Z/20261012T120000Z", "same", id="inside"),
        pytest.param("20261012T110000Z/PT1H", "same", id="inside_with_duration"),
        pytest.param("20261012T100000Z/20261013T020000Z", "same", id="the_range"),
        pytest.param(
            "20261012T090000Z/20261012T110000Z",
            "20261012T100000Z/20261012T110000Z",
            id="over_start",
        ),
        pytest.param(
            "20261013T010000Z/20261013T030000Z", "20261013T010000Z/20261013T020000Z", id="over_end"
        ),
        pytest.param(
            "20261011T000000Z/P5D",
            "20261012T100000Z/20261013T020000Z",
            id="over_both_with_duration",
        ),
        pytest.param("20261012T110000Z/P0D", "same", id="no_length"),
        pytest.param("20261012T100000Z/PT1H", "same", id="from_start_with_duration"),
        pytest.param("20261013T010000Z/PT1H", "same", id="to_end_with_duration"),
        pytest.param(
            "20261012T090000Z/PT2H",
            "20261012T100000Z/20261012T110000Z",
            id="over_start_with_duration",
        ),
        pytest.param(
            "20261013T010000Z/PT2H",
            "20261013T010000Z/20261013T020000Z",
            id="over_end_with_duration",
        ),
        pytest.param("20261012T080000Z/20261012T100000Z", None, id="ends_at_start"),
        pytest.param("20261013T020000Z/20261013T030000Z", None, id="starts_at_end"),
        pytest.param("20261011T120000Z/PT1H", None, id="before"),
    ],
)
def test_utc_period(value: str, expected: str | None) -> None:
    expected = value if expected == "same" else expected
    assert _cut(f"FREEBUSY:{value}") == ([f"FREEBUSY:{expected}"] if expected else [])


def test_period_parameters_are_kept() -> None:
    assert _cut("FREEBUSY;FBTYPE=BUSY-TENTATIVE;X-P=1:20261013T010000Z/20261013T030000Z") == [
        "FREEBUSY;FBTYPE=BUSY-TENTATIVE;X-P=1:20261013T010000Z/20261013T020000Z"
    ]


def test_comma_separated_periods_become_one_line_each_sorted_by_time() -> None:
    """RFC 5545 section 3.8.2.6: ascending, by start and then by end"""
    assert _cut(
        "FREEBUSY;FBTYPE=BUSY-TENTATIVE:20261012T150000Z/PT2H,20261012T110000Z/PT1H\n"
        "FREEBUSY:20261012T150000Z/PT1H,20261011T090000Z/PT1H\n"
        "FREEBUSY:20261012T090000Z/20261012T130000Z"
    ) == [
        "FREEBUSY:20261012T100000Z/20261012T130000Z",
        "FREEBUSY;FBTYPE=BUSY-TENTATIVE:20261012T110000Z/PT1H",
        "FREEBUSY:20261012T150000Z/PT1H",
        "FREEBUSY;FBTYPE=BUSY-TENTATIVE:20261012T150000Z/PT2H",
    ]


def test_periods_are_sorted_by_the_times_they_are_cut_to() -> None:
    assert _cut(
        "FREEBUSY:20261012T080000Z/20261012T120000Z\nFREEBUSY:20261012T090000Z/20261012T110000Z"
    ) == [
        "FREEBUSY:20261012T100000Z/20261012T110000Z",
        "FREEBUSY:20261012T100000Z/20261012T120000Z",
    ]


def test_bound_is_taken_to_the_second() -> None:
    component = _freebusy("FREEBUSY:20261012T100000Z/PT1H")
    result = cut_freebusy(component, START.replace(microsecond=500000), END)
    assert _lines(result, "FREEBUSY") == ["FREEBUSY:20261012T100000Z/PT1H"]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ## Berlin is UTC+2 on this day
        pytest.param(
            ";TZID=Europe/Berlin:20261012T110000/20261012T140000",
            ":20261012T100000Z/20261012T120000Z",
            id="cut",
        ),
        pytest.param(
            ";TZID=Europe/Berlin;FBTYPE=BUSY-UNAVAILABLE:20261012T140000/PT1H",
            ";FBTYPE=BUSY-UNAVAILABLE:20261012T120000Z/20261012T130000Z",
            id="inside_with_duration",
        ),
        pytest.param(
            ";TZID=Europe/Berlin:20261012T160000/20261013T180000",
            ":20261012T140000Z/20261013T020000Z",
            id="over_a_day",
        ),
        pytest.param(
            ";TZID=Europe/Berlin:20261011T100000/20261011T110000", None, id="a_day_before_the_range"
        ),
        pytest.param(
            ";TZID=Europe/Berlin:20261012T110000/20261012T120000", None, id="ends_at_start"
        ),
        ## Xandikos on icalendar 6
        pytest.param(
            ";TZID=UTC;VALUE=PERIOD:20261012T110000Z/20261012T120000Z",
            ";VALUE=PERIOD:20261012T110000Z/20261012T120000Z",
            id="tzid_utc_on_utc_times",
        ),
    ],
)
def test_period_with_tzid_is_converted_to_utc(
    line: str, expected: str | None, process_tz: str
) -> None:
    got = _cut(f"FREEBUSY{line}")
    assert got == ([f"FREEBUSY{expected}"] if expected else [])


def test_period_over_a_clock_change_is_placed_by_its_duration() -> None:
    """Berlin goes from UTC+2 to UTC+1 on 2026-10-25 at 01:00 UTC"""
    component = _freebusy("", "DTSTART:20261024T000000Z\nDTEND:20261027T000000Z")
    period = vPeriod(
        (datetime(2026, 10, 25, 1, tzinfo=ZoneInfo("Europe/Berlin")), timedelta(hours=4))
    )
    component["FREEBUSY"] = period
    [line] = _lines(
        cut_freebusy(
            component, datetime(2026, 10, 24, tzinfo=UTC), datetime(2026, 10, 27, tzinfo=UTC)
        ),
        "FREEBUSY",
    )
    assert line.endswith(":20261024T230000Z/20261025T030000Z")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param("20261025T010000/20261025T050000", "20261024T230000Z/20261025T040000Z"),
        pytest.param("20261025T010000/20261027T050000", "20261024T230000Z/20261027T040000Z"),
        pytest.param("20261025T010000/PT4H", "20261024T230000Z/20261025T030000Z"),
    ],
    ids=["end", "end_after_days", "duration"],
)
def test_parsed_period_over_a_clock_change_has_the_end_it_says(value: str, expected: str) -> None:
    """Berlin goes from UTC+2 to UTC+1 on 2026-10-25 at 01:00 UTC"""
    result = cut_freebusy(_freebusy(f"FREEBUSY;TZID=Europe/Berlin:{value}", ""))
    assert _lines(result, "FREEBUSY") == [f"FREEBUSY:{expected}"]


@pytest.mark.parametrize(
    ("fold", "expected"),
    [(0, "20261025T003000Z/20261025T004500Z"), (1, "20261025T013000Z/20261025T014500Z")],
)
def test_second_of_two_times_is_told_from_the_first(fold: int, expected: str) -> None:
    start = datetime(2026, 10, 25, 2, 30, tzinfo=ZoneInfo("Europe/Berlin"), fold=fold)
    component = _freebusy("", "")
    component["FREEBUSY"] = vPeriod((start, start + timedelta(minutes=15)))
    component["FREEBUSY"].end = start.replace(minute=45)
    component["FREEBUSY"].params["TZID"] = "Europe/Berlin"
    [line] = _lines(cut_freebusy(component), "FREEBUSY")
    assert line.endswith(f":{expected}")


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(":20261012T120000/20261012T130000", id="floating"),
        pytest.param(":20261012T120000/PT1H", id="floating_with_duration"),
        pytest.param(";TZID=Nowhere:20261012T120000/20261012T130000", id="unknown_tzid"),
        pytest.param(
            ";TZID=Europe/Berlin:20261011T120000/P1D", id="duration_of_a_day_in_a_time_zone"
        ),
        pytest.param(
            ";TZID=Europe/Berlin:20260329T023000/20260329T030000",
            id="ends_before_it_starts_as_the_start_is_skipped_by_the_clock_change",
        ),
    ],
)
def test_period_that_cant_be_placed_raises(line: str) -> None:
    ## icalendar 6 can't read a period with an unknown TZID
    try:
        component = _freebusy(f"FREEBUSY{line}")
    except ValueError:
        return
    with pytest.raises(ValueError):
        cut_freebusy(component, START, END)


CUSTOM_ZONE = """BEGIN:VTIMEZONE
TZID:{1}
BEGIN:STANDARD
DTSTART:19700101T000000
TZOFFSETFROM:{0}
TZOFFSETTO:{0}
END:STANDARD
END:VTIMEZONE
"""


@pytest.mark.parametrize(
    ("lines", "times"),
    [
        pytest.param("FREEBUSY;TZID={}:20261012T120000/20261012T130000", TIMES, id="period"),
        pytest.param("FREEBUSY;TZID={}:20261012T120000/PT1H", TIMES, id="period_with_duration"),
        pytest.param("", "DTSTART;TZID={}:20261012T120000\nDTEND:20261014T020000Z", id="dtstart"),
        pytest.param("", "DTSTART:20261011T100000Z\nDTEND;TZID={}:20261012T120000", id="dtend"),
    ],
)
@pytest.mark.parametrize("tzid", ["Custom", "/example.org/Custom"])
@pytest.mark.parametrize("offset", ["+0300", "-0500"])
def test_time_zone_of_the_calendar_raises(lines: str, times: str, offset: str, tzid: str) -> None:
    """The component has the TZID only, and other calendars may define it in another way"""
    component = _freebusy(lines.format(tzid), times.format(tzid), CUSTOM_ZONE.format(offset, tzid))
    with pytest.raises(ValueError, match=f"known TZID {tzid}|known TZID$"):
        cut_freebusy(component, START, END)


@pytest.mark.parametrize(
    "tzid",
    [
        "W. Europe Standard Time",
        "/example.org/Europe/Berlin",
        "/Europe/Berlin",
        "posixrules",
        "posix/Europe/Berlin",
        "europe/berlin",
        "localtime",
    ],
)
@pytest.mark.parametrize(
    ("lines", "times"),
    [
        pytest.param("FREEBUSY;TZID={}:20261012T120000/20261012T130000", TIMES, id="period"),
        pytest.param("", "DTSTART;TZID={}:20261012T120000\nDTEND:20261014T020000Z", id="dtstart"),
        pytest.param("", "DTSTART:20261011T100000Z\nDTEND;TZID={}:20261012T120000", id="dtend"),
    ],
)
@pytest.mark.parametrize("read_before", ["", CUSTOM_ZONE], ids=["", "defined_elsewhere"])
@pytest.mark.parametrize("calendar_lines", ["", CUSTOM_ZONE], ids=["", "defined"])
def test_name_that_is_not_in_the_time_zone_database_raises(
    lines: str, times: str, tzid: str, read_before: str, calendar_lines: str
) -> None:
    """icalendar knows some of them, but the calendar may define them in another way"""
    tzp.use_default()
    lines, times = lines.format(tzid), times.format(tzid)
    try:
        _freebusy(lines, times, read_before.format("-0500", tzid))
        component = _freebusy(lines, times, calendar_lines.format("+0300", tzid))
        with pytest.raises(ValueError, match="known TZID"):
            cut_freebusy(component, START, END)
    except ValueError:
        ## icalendar 6 can't read a period with an unknown TZID
        assert icalendar.__version__.startswith("6.")
    finally:
        tzp.use_default()


@pytest.mark.parametrize(
    "zone",
    [
        pytest.param(timezone(timedelta(hours=2)), id="offset"),
        pytest.param(timezone(timedelta(hours=2), "CEST"), id="named_offset"),
        pytest.param(ZoneInfo("Europe/Berlin"), id="zoneinfo"),
        pytest.param(UTC, id="utc"),
    ],
)
def test_component_made_with_icalendar_is_cut(zone: tzinfo) -> None:
    component = FreeBusy()
    component.add("DTSTART", datetime(2026, 10, 11, 16, tzinfo=UTC).astimezone(zone))
    component.add("DTEND", datetime(2026, 10, 12, 16, tzinfo=UTC).astimezone(zone))
    start = datetime(2026, 10, 12, 14, tzinfo=UTC).astimezone(zone)
    component.add("FREEBUSY", (start, start + timedelta(hours=1)))
    result = cut_freebusy(component, START, END)
    assert sorted(_lines(result, "DT")) == ["DTEND:20261012T160000Z", "DTSTART:20261012T100000Z"]
    [line] = _lines(result, "FREEBUSY")
    assert line.endswith(":20261012T140000Z/20261012T150000Z")


@pytest.fixture
def zone_names() -> Iterator[Callable[[], set[str]]]:
    freebusy._zone_names.cache_clear()
    yield freebusy._zone_names
    freebusy._zone_names.cache_clear()


def test_localtime_is_no_time_zone(
    zone_names: Callable[[], set[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """On Debian it's in the time zone database, as a link to the zone of the machine"""
    monkeypatch.setattr(freebusy, "available_timezones", lambda: {"Europe/Berlin", "localtime"})
    assert zone_names() == {"Europe/Berlin"}


@pytest.mark.parametrize("tzid", ["Europe", "A" * 300])
def test_tzid_the_system_fails_on_raises_valueerror(tzid: str) -> None:
    """zoneinfo raises OSError for them on Python 3.10 to 3.12"""
    component = _freebusy("")
    period = vPeriod((datetime(2026, 10, 12, 12), timedelta(hours=1)))
    period.params["TZID"] = tzid
    component["FREEBUSY"] = period
    with pytest.raises(ValueError, match="known TZID"):
        cut_freebusy(component, START, END)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        pytest.param(START, END, RANGE, id="both"),
        pytest.param(
            START, None, ["DTSTART:20261012T100000Z", "DTEND:20261014T020000Z"], id="open_end"
        ),
        pytest.param(
            None, END, ["DTSTART:20261011T100000Z", "DTEND:20261013T020000Z"], id="open_start"
        ),
        pytest.param(None, None, ["DTSTART:20261011T100000Z", "DTEND:20261014T020000Z"], id="open"),
        pytest.param(
            datetime(2026, 10, 12, 12, 0, 0, 500000, tzinfo=ZoneInfo("Europe/Berlin")),
            END,
            RANGE,
            id="zoned_with_microseconds",
        ),
    ],
)
def test_dtstart_and_dtend(
    start: datetime | None, end: datetime | None, expected: list[str]
) -> None:
    result = cut_freebusy(_freebusy(""), start, end)
    assert sorted(_lines(result, "DT")) == sorted(expected)


@pytest.mark.parametrize(
    ("times", "expected"),
    [
        pytest.param("", RANGE, id="missing"),
        pytest.param(
            "DTSTART:20261012T120000Z\nDTEND:20261012T180000Z",
            ["DTSTART:20261012T120000Z", "DTEND:20261012T180000Z"],
            id="inside_the_range",
        ),
        pytest.param(
            "DTSTART;TZID=Europe/Berlin:20261012T140000\nDTEND;TZID=Europe/Berlin:20261012T160000",
            ["DTSTART:20261012T120000Z", "DTEND:20261012T140000Z"],
            id="zoned",
        ),
        pytest.param(
            "DTSTART:20261012T120000Z",
            ["DTSTART:20261012T120000Z", "DTEND:20261013T020000Z"],
            id="only_dtstart",
        ),
        pytest.param("DURATION:PT1H", RANGE, id="only_duration"),
    ],
)
def test_component_times_are_cut_and_added(times: str, expected: list[str]) -> None:
    result = cut_freebusy(_freebusy("", times), START, END)
    assert sorted(_lines(result, "DT")) == sorted(expected)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        pytest.param(START, END, RANGE, id="both"),
        pytest.param(
            START, None, ["DTSTART:20261012T100000Z", "DTEND:20261014T100000Z"], id="open_end"
        ),
        pytest.param(
            None, END, ["DTSTART:20261011T100000Z", "DTEND:20261013T020000Z"], id="open_start"
        ),
        pytest.param(None, None, ["DTSTART:20261011T100000Z", "DURATION:P3D"], id="open"),
    ],
)
def test_duration_is_replaced_by_dtend(
    start: datetime | None, end: datetime | None, expected: list[str]
) -> None:
    result = cut_freebusy(_freebusy("", "DTSTART:20261011T100000Z\nDURATION:P3D"), start, end)
    assert sorted(_lines(result, "DT", "DURATION")) == sorted(expected)


@pytest.mark.parametrize(
    "times",
    [
        pytest.param("DTSTART:20261011T100000Z\nDURATION:PT1H", id="ends_before_the_range"),
        pytest.param("DTSTART:20261011T100000Z\nDURATION:P1D", id="ends_at_start"),
        pytest.param(
            "DTSTART;TZID=Europe/Berlin:20261011T100000\nDURATION:P3D", id="days_in_a_time_zone"
        ),
        pytest.param("DTSTART:20261011T100000Z\nDURATION:P1D\nDURATION:P2D", id="two_durations"),
        pytest.param("DTSTART:99991231T000000Z\nDURATION:P2D", id="after_the_last_date_time"),
    ],
)
def test_duration_that_cant_be_used_raises(times: str) -> None:
    with pytest.raises(ValueError):
        cut_freebusy(_freebusy("", times), START, END)


@pytest.mark.parametrize(("start", "end"), [(START, None), (None, END)])
def test_missing_property_on_an_open_side_isnt_added(
    start: datetime | None, end: datetime | None
) -> None:
    result = cut_freebusy(_freebusy("", ""), start, end)
    assert _lines(result, "DT") == (RANGE[:1] if end is None else RANGE[1:])


def test_date_range_is_in_the_process_time_zone(process_tz: str) -> None:
    start, end = date(2026, 10, 12), date(2026, 10, 13)
    result = cut_freebusy(_freebusy(""), start, end)
    assert result.decoded("DTSTART") == datetime(2026, 10, 12).astimezone()
    assert result.decoded("DTEND") == datetime(2026, 10, 13).astimezone()


def test_other_properties_are_kept_and_the_original_not_changed() -> None:
    lines = (
        "UID:fb-1\nORGANIZER;CN=A:mailto:a@example.com\nURL:https://example.com/\nX-A;X-P=2:1\n"
        "FREEBUSY:20261011T110000Z/20261012T110000Z\nFREEBUSY:20261011T110000Z/PT1H"
    )
    component = _freebusy(lines)
    before = component.to_ical()
    result = cut_freebusy(component, START, END)
    assert component.to_ical() == before
    assert sorted(_lines(result, "UID", "ORGANIZER", "URL", "X-A")) == [
        "ORGANIZER;CN=A:mailto:a@example.com",
        "UID:fb-1",
        "URL:https://example.com/",
        "X-A;X-P=2:1",
    ]
    assert result.name == "VFREEBUSY"


def test_shared_parameters_of_one_line_stay_as_they_are() -> None:
    """icalendar gives all periods of one line the same parameters object"""
    component = _freebusy(
        "FREEBUSY;TZID=UTC;FBTYPE=BUSY:20261012T090000Z/PT2H,20261012T120000Z/PT1H"
    )
    cut_freebusy(component, START, END)
    assert {p.params["TZID"] for p in component["FREEBUSY"]} == {"UTC"}


@pytest.mark.parametrize("count", [0, 1, 2])
def test_result_reads_like_a_parsed_one(count: int) -> None:
    periods = "\n".join(f"FREEBUSY:20261012T1{n}0000Z/PT30M" for n in range(1, count + 1))
    result = cut_freebusy(_freebusy(periods), START, END)
    again = Calendar.from_ical(
        b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:x\r\n" + result.to_ical() + b"END:VCALENDAR\r\n"
    ).walk("VFREEBUSY")[0]
    assert type(result.get("FREEBUSY")) is type(again.get("FREEBUSY"))


@pytest.mark.parametrize(
    ("lines", "times"),
    [
        pytest.param("FBTYPE:BUSY", TIMES, id="fbtype_property_as_radicale"),
        pytest.param("", "DTSTART;VALUE=DATE:20261012\nDTEND;VALUE=DATE:20261013", id="dates"),
        pytest.param("", "DTSTART:20261011T090000\nDTEND:20261014T110000", id="floating"),
        pytest.param(
            "", "DTSTART;TZID=Nowhere:20261012T090000\nDTEND:20261013T090000Z", id="unknown_tzid"
        ),
        pytest.param(
            "",
            "DTSTART:20261011T100000Z\nDTSTART:20261011T110000Z\nDTEND:20261014T020000Z",
            id="two_dtstart",
        ),
        pytest.param("", "DTSTART:20261014T100000Z\nDTEND:20261015T100000Z", id="after_the_range"),
        pytest.param("", "DTSTART:20261011T100000Z\nDTEND:20261012T100000Z", id="ends_at_start"),
        pytest.param("", "DTSTART:20261013T020000Z\nDTEND:20261014T000000Z", id="starts_at_end"),
    ],
)
def test_component_that_cant_be_cut_raises(lines: str, times: str) -> None:
    with pytest.raises(ValueError):
        cut_freebusy(_freebusy(lines, times), START, END)


def test_value_that_isnt_a_period_raises() -> None:
    component = _freebusy("")
    component["FREEBUSY"] = ["busy"]
    with pytest.raises(ValueError, match="not a period"):
        cut_freebusy(component, START, END)


@pytest.mark.parametrize("end", [START, START - timedelta(hours=1)], ids=["empty", "inverted"])
def test_range_not_ending_after_its_start_raises(end: datetime) -> None:
    with pytest.raises(ValueError, match="doesn't end after it starts"):
        cut_freebusy(_freebusy(""), START, end)


@pytest.mark.parametrize(
    ("start", "end"),
    [
        pytest.param(datetime.max.replace(tzinfo=timezone(timedelta(hours=-12))), None, id="max"),
        pytest.param(None, datetime.min.replace(tzinfo=timezone(timedelta(hours=14))), id="min"),
    ],
)
def test_bound_out_of_what_utc_can_hold_raises(
    start: datetime | None, end: datetime | None
) -> None:
    with pytest.raises(ValueError, match="doesn't end after it starts"):
        cut_freebusy(_freebusy(""), start, end)


def test_period_ending_after_the_last_date_time_raises_valueerror() -> None:
    component = _freebusy("")
    component["FREEBUSY"] = vPeriod(
        (datetime.max.replace(tzinfo=UTC) - timedelta(hours=1), timedelta(minutes=30))
    )
    component["FREEBUSY"].duration = timedelta(hours=2)
    with pytest.raises(ValueError):
        cut_freebusy(component, START, END)


def test_dtstart_out_of_what_utc_can_hold_raises_valueerror() -> None:
    component = _freebusy("")
    component.DTSTART = datetime(2026, 10, 12, tzinfo=UTC)
    component["DTSTART"].dt = datetime.max.replace(tzinfo=timezone(timedelta(hours=-12)))
    with pytest.raises(ValueError):
        cut_freebusy(component, START, END)


def test_subcomponents_are_kept() -> None:
    component = _freebusy("")
    component.add_component(Event())
    result = cut_freebusy(component, START, END)
    assert [part.name for part in result.subcomponents] == ["VEVENT"]
    result.subcomponents.clear()
    assert len(component.subcomponents) == 1


def test_dtend_goes_before_duration() -> None:
    times = "DTSTART:20261011T100000Z\nDTEND:20261012T180000Z\nDURATION:PT1H"
    result = cut_freebusy(_freebusy("", times), START, END)
    assert sorted(_lines(result, "DT", "DURATION")) == [
        "DTEND:20261012T180000Z",
        "DTSTART:20261012T100000Z",
    ]


def test_changing_the_result_leaves_the_original_alone() -> None:
    component = _freebusy("FREEBUSY:20261012T120000Z/PT1H,20261012T140000Z/PT1H")
    before = component.to_ical()
    result = cut_freebusy(component, START, END)
    result["FREEBUSY"][0].params["FBTYPE"] = "FREE"
    result["FREEBUSY"][0].params["X-P"] = "1"
    assert component.to_ical() == before
    result.add_component(Event())
    assert component.to_ical() == before


def test_adding_to_the_result_leaves_the_original_alone() -> None:
    component = _freebusy(
        "ATTENDEE:mailto:a@example.com\nATTENDEE:mailto:b@example.com\n"
        "FREEBUSY;X-P=a,b:20261012T120000Z/PT1H,20261012T140000Z/PT1H"
    )
    component.add_component(Event())
    before = component.to_ical()
    result = cut_freebusy(component, START, END)
    result.add("ATTENDEE", "mailto:c@example.com")
    result["FREEBUSY"][0].params["X-P"].append("c")
    result.add_component(Event())
    assert component.to_ical() == before


def test_periods_of_one_line_share_their_parameters() -> None:
    """As icalendar reads them, so a line with many periods and parameters stays small"""
    values = "20261012T120000Z/PT1H,20261012T140000Z/PT1H"
    component = _freebusy(f"FREEBUSY;X-P=a,b:{values}\nFREEBUSY;X-P=a,b:{values}")
    for periods in (component["FREEBUSY"], cut_freebusy(component, START, END)["FREEBUSY"]):
        assert len({id(period.params) for period in periods}) == 2
        assert {tuple(period.params["X-P"]) for period in periods} == {("a", "b")}


def _pytz() -> None:
    pytest.importorskip("pytz")
    tzp.use_pytz()


@pytest.mark.parametrize("use", [tzp.use_default, _pytz], ids=["zoneinfo", "pytz"])
def test_property_with_a_time_zone_of_the_calendar_is_kept(use: Callable[[], None]) -> None:
    use()
    try:
        component = _freebusy(
            "RECURRENCE-ID;TZID=Custom:20261012T120000",
            TIMES,
            CUSTOM_ZONE.format("+0300", "Custom"),
        )
        result = cut_freebusy(component, START, END)
        assert _lines(result, "RECURRENCE-ID") == ["RECURRENCE-ID;TZID=Custom:20261012T120000"]
    finally:
        tzp.use_default()


@pytest.mark.parametrize("use", [tzp.use_default, _pytz], ids=["zoneinfo", "pytz"])
@pytest.mark.parametrize(
    ("start", "expected"),
    [
        ## RFC 5545 section 3.3.5: the first of the two
        pytest.param("20261025T023000", "20261025T003000Z", id="time_that_occurs_twice"),
        pytest.param("20400712T140000", "20400712T120000Z", id="after_2037"),
    ],
)
def test_time_with_tzid_is_the_same_with_zoneinfo_and_pytz(
    start: str, expected: str, use: Callable[[], None]
) -> None:
    use()
    try:
        end = datetime.strptime(start, "%Y%m%dT%H%M%S") + timedelta(minutes=15)
        period = _freebusy(f"FREEBUSY;TZID=Europe/Berlin:{start}/{end:%Y%m%dT%H%M%S}", "")
        utc_end = datetime.strptime(expected, "%Y%m%dT%H%M%SZ") + timedelta(minutes=15)
        assert _lines(cut_freebusy(period), "FREEBUSY") == [
            f"FREEBUSY:{expected}/{utc_end:%Y%m%dT%H%M%SZ}"
        ]
        times = f"DTSTART;TZID=Europe/Berlin:{start}\nDURATION:PT15M"
        result = cut_freebusy(_freebusy("", times), end=datetime(2050, 1, 1, tzinfo=UTC))
        assert _lines(result, "DTSTART") == [f"DTSTART:{expected}"]
        assert _lines(result, "DTEND") == [f"DTEND:{utc_end:%Y%m%dT%H%M%SZ}"]
    finally:
        tzp.use_default()


@pytest.mark.skipif(
    icalendar.__version__.startswith("6."), reason="icalendar 6 reads it as a local time"
)
@pytest.mark.parametrize("use", [tzp.use_default, _pytz], ids=["zoneinfo", "pytz"])
def test_utc_period_with_tzid_stays_in_utc(use: Callable[[], None]) -> None:
    use()
    try:
        value = "20261012T140000Z/20261012T150000Z"
        assert _cut(f"FREEBUSY;TZID=Europe/Berlin:{value}") == [f"FREEBUSY:{value}"]
    finally:
        tzp.use_default()


@pytest.mark.parametrize("use", [tzp.use_default, _pytz], ids=["zoneinfo", "pytz"])
def test_time_before_the_first_date_time_raises_valueerror(use: Callable[[], None]) -> None:
    use()
    try:
        component = FreeBusy()
        component["FREEBUSY"] = period = vPeriod((datetime(1, 1, 1, 3, 4), timedelta(hours=1)))
        period.params["TZID"] = "Asia/Karachi"
        with pytest.raises(ValueError, match="has no UTC time"):
            cut_freebusy(component)
    finally:
        tzp.use_default()


def test_tzid_goes_before_the_time_zone_it_was_read_in() -> None:
    """pytz doesn't have all names, and icalendar takes the others from the calendar"""
    zone = tzoffset(None, 3 * 60 * 60)
    component = _freebusy("", "DTSTART;TZID=Europe/Berlin:20261012T120000\nDURATION:PT12H")
    component["DTSTART"].dt = datetime(2026, 10, 12, 12, tzinfo=zone)
    period = vPeriod((datetime(2026, 10, 12, 14, tzinfo=zone), timedelta(hours=1)))
    period.params["TZID"] = "Europe/Berlin"
    period.params["VALUE"] = "PERIOD"
    component["FREEBUSY"] = period
    assert sorted(_lines(cut_freebusy(component, START, END))) == [
        "DTEND:20261012T220000Z",
        "DTSTART:20261012T100000Z",
        "FREEBUSY;VALUE=PERIOD:20261012T120000Z/20261012T130000Z",
    ]


def test_time_zone_of_the_calendar_isnt_used() -> None:
    """dateutil doesn't come back from a VTIMEZONE with FREQ=SECONDLY"""

    class Endless(tzinfo):
        def utcoffset(self, dt: datetime | None) -> timedelta:
            raise AssertionError

        tzname = dst = utcoffset

    component = _freebusy("", "DTSTART;TZID=Custom:20261012T120000\nDTEND:20261014T020000Z")
    component["DTSTART"].dt = datetime(2026, 10, 12, 12, tzinfo=Endless())
    with pytest.raises(ValueError, match="known TZID"):
        cut_freebusy(component, START, END)


@pytest.mark.parametrize(
    "zone",
    [
        pytest.param(tzoffset(None, 3 * 60 * 60), id="with_time_zone"),
        pytest.param(None, id="without_time_zone"),
    ],
)
@pytest.mark.parametrize("tzid", ["", ["Europe/Berlin", "UTC"]], ids=["empty", "two"])
def test_tzid_that_is_no_name_raises(tzid: str | list[str], zone: tzinfo | None) -> None:
    """icalendar 6 reads an empty one as the time zone of the calendar, also with pytz"""
    period = vPeriod((datetime(2026, 10, 12, 12, tzinfo=zone), timedelta(hours=1)))
    period.params["TZID"] = tzid
    component = _freebusy("")
    component["FREEBUSY"] = period
    with pytest.raises(ValueError, match="known TZID"):
        cut_freebusy(component, START, END)


@pytest.mark.parametrize(
    "error", [ZoneInfoNotFoundError, IndexError, PermissionError, struct.error, AssertionError]
)
def test_time_zone_that_is_gone_raises_valueerror(
    error: type[Exception], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The tzdata may be updated while the process runs"""

    def gone(key: str) -> ZoneInfo:
        raise error(key)

    component = _freebusy("FREEBUSY;TZID=Europe/Berlin:20261012T120000/PT1H")
    monkeypatch.setattr(freebusy, "ZoneInfo", gone)
    with pytest.raises(ValueError, match="known TZID"):
        cut_freebusy(component, START, END)


def test_period_whose_time_zone_has_no_offset_raises() -> None:
    class NoOffset(tzinfo):
        def utcoffset(self, dt: datetime | None) -> None:
            return None

        tzname = dst = utcoffset

    period = vPeriod((datetime(2026, 10, 12, 12, tzinfo=NoOffset()), timedelta(hours=1)))
    component = _freebusy("")
    component["FREEBUSY"] = period
    with pytest.raises(ValueError, match="known TZID"):
        cut_freebusy(component, START, END)


def test_period_whose_end_has_no_time_zone_raises() -> None:
    component = _freebusy("FREEBUSY:20261012T120000Z/20261012T130000Z")
    component["FREEBUSY"].end = datetime(2026, 10, 12, 13)
    with pytest.raises(ValueError, match="known TZID"):
        cut_freebusy(component, START, END)


def test_fixed_offset_goes_before_the_tzid() -> None:
    """icalendar takes the name of a time zone as TZID, which may be another one in the database"""
    zone = timezone(timedelta(hours=10), "EST")
    component = _freebusy("", "DTSTART;TZID=EST:20261012T200000\nDTEND:20261014T020000Z")
    component["DTSTART"].dt = datetime(2026, 10, 12, 22, tzinfo=zone)
    assert _lines(cut_freebusy(component, START, END), "DTSTART") == ["DTSTART:20261012T120000Z"]


def test_deeply_nested_component_is_cut() -> None:
    component = inner = _freebusy("FREEBUSY:20261012T120000Z/PT1H")
    for _ in range(5000):
        inner.subcomponents = [Event()]
        inner = inner.subcomponents[0]
    ## pytest takes minutes to show a RecursionError of nested components
    try:
        result = cut_freebusy(component, START, END)
    except RecursionError:
        result = None
    assert result is not None
    assert len(result.subcomponents) == 1


def test_other_component_raises() -> None:
    with pytest.raises(ValueError, match="VEVENT"):
        cut_freebusy(Event(), START, END)


@pytest.mark.parametrize("year", [1, 9999])
def test_extreme_range(year: int) -> None:
    """No OverflowError, whatever the range and the time zone of the process"""
    edge = datetime(year, 1 if year == 1 else 12, 1 if year == 1 else 31, 12, tzinfo=UTC)
    line = "FREEBUSY:20261012T110000Z/20261012T120000Z\nFREEBUSY:20261012T110000Z/PT1H"
    bounds = (edge, END) if year == 1 else (START, edge)
    assert len(_lines(cut_freebusy(_freebusy(line), *bounds), "FREEBUSY")) == 2
