"""Cutting VFREEBUSY components to a time range."""

from __future__ import annotations

import struct
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from functools import cache
from typing import Any
from zoneinfo import ZoneInfo, available_timezones

from icalendar import Component, Parameters
from icalendar.prop import vPeriod

from .utils import DT_MAX, DT_MIN, _normalize_dt


def _bound(value: date | datetime | None, default: datetime) -> datetime:
    """A range bound in UTC, to the second as iCalendar has it"""
    if value is None:
        return default
    try:
        return _normalize_dt(value).astimezone(timezone.utc).replace(microsecond=0)
    except OverflowError:
        return DT_MIN if value.year == datetime.min.year else DT_MAX


def _to_utc(value: datetime) -> datetime:
    try:
        return value.astimezone(timezone.utc)
    except OverflowError as err:
        raise ValueError(f"{value} has no UTC time") from err


## localtime is a link to the zone of the machine on Debian
_zone_names = cache(lambda: available_timezones() - {"localtime"})


def _in_zone(value: datetime, params: Parameters) -> datetime:
    """The value in the time zone its TZID has in the time zone database"""
    ## icalendar writes a TZID like UTC+02:00 for a fixed offset
    if "TZID" not in params or isinstance(value.tzinfo, timezone):
        return value
    tzid = str(params["TZID"])
    if tzid not in _zone_names():
        raise ValueError(f"a time of the VFREEBUSY has the unknown TZID {tzid}")
    ## icalendar 7 ignores the TZID of a period in UTC
    if str(value.tzinfo) == "UTC":
        return value
    ## icalendar 7 leaves it to the reader to apply the TZID of a period, and pytz has no
    ## clock changes after 2037 and takes the second of two possible times
    try:
        return value.replace(tzinfo=ZoneInfo(tzid))
    ## what zoneinfo raises, besides ValueError, for a file that has gone or become broken
    ## since the names were read
    except (AssertionError, LookupError, OSError, struct.error) as err:
        raise ValueError(f"a time of the VFREEBUSY has the unknown TZID {tzid}") from err


def _time(component: Component, name: str) -> datetime:
    """DTSTART or DTEND, with its time zone"""
    value = getattr(component[name], "dt", None)
    if isinstance(value, datetime):
        value = _in_zone(value, component[name].params)
        if value.utcoffset() is not None:
            return value
    raise ValueError(f"{name} of the VFREEBUSY is not a date-time in UTC or with a known TZID")


def _utc_property(component: Component, name: str) -> datetime | None:
    """DTSTART or DTEND in UTC, None if it's missing"""
    return _to_utc(_time(component, name)) if name in component else None


def _end(start: datetime, duration: timedelta) -> datetime:
    """start + duration in UTC"""
    ## RFC 5545 section 3.3.6: the length of a day depends on the time zone, that of 24
    ## hours doesn't, and icalendar has no difference between the two
    if duration.days and start.tzname() != "UTC":
        raise ValueError(f"{duration} after {start} is not a fixed time")
    try:
        return _to_utc(start) + duration
    except OverflowError as err:
        raise ValueError(f"{duration} after {start} is after the last date-time") from err


def _utc_end(component: Component) -> datetime | None:
    """DTEND or DTSTART + DURATION in UTC, None if it's missing"""
    if "DTEND" in component or not ("DTSTART" in component and "DURATION" in component):
        return _utc_property(component, "DTEND")
    duration = getattr(component["DURATION"], "dt", None)
    if not isinstance(duration, timedelta):
        raise ValueError("DURATION of the VFREEBUSY is not a duration")
    return _end(_time(component, "DTSTART"), duration)


def _utc_period(period: vPeriod) -> tuple[datetime, datetime]:
    start, end = _in_zone(period.start, period.params), _in_zone(period.end, period.params)
    if start.utcoffset() is None or end.utcoffset() is None:
        raise ValueError(f"{period!r} is neither in UTC nor has a known TZID")
    utc_start = _to_utc(start)
    utc_end = _end(start, period.duration) if period.by_duration else _to_utc(end)
    if utc_end < utc_start:
        raise ValueError(f"{period!r} ends before it starts")
    return utc_start, utc_end


def _copy(value: Any) -> Any:
    return list(value) if isinstance(value, list) else value


def _without_tzid(params: Parameters, copies: dict[int, Parameters]) -> Parameters:
    """A copy, the same one for all periods of a line, as icalendar gives them the same"""
    if id(params) not in copies:
        ## RFC 5545 section 3.2.19 allows no TZID on UTC times
        kept = {name: _copy(value) for name, value in params.items() if name != "TZID"}
        copies[id(params)] = Parameters(kept)
    return copies[id(params)]


def _cut_period(
    period: vPeriod, low: datetime, high: datetime, copies: dict[int, Parameters]
) -> tuple[tuple[datetime, datetime], vPeriod] | None:
    """The part of the period within the range, with its sort key"""
    start, end = _utc_period(period)
    if not (start < high and end > low):
        return None
    if period.by_duration and low <= start and end <= high and "TZID" not in period.params:
        cut = vPeriod((start, period.duration))
    else:
        cut = vPeriod((max(start, low), min(end, high)))
    ## icalendar gives a new period VALUE=PERIOD, and 6.x also TZID=UTC
    cut.params = _without_tzid(period.params, copies)
    return (cut.start, cut.end), cut


def _periods(component: Component) -> Iterator[vPeriod]:
    periods = component.get("FREEBUSY", [])
    for period in periods if isinstance(periods, list) else [periods]:
        if not isinstance(period, vPeriod):
            raise ValueError(f"FREEBUSY value that is not a period: {period!r}")
        yield period


def cut_freebusy(
    component: Component,
    start: date | datetime | None = None,
    end: date | datetime | None = None,
) -> Component:
    """The part of a VFREEBUSY within a time range, as a new component.

    The FREEBUSY periods are cut to the range, and those outside it left
    out.  Periods with a TZID from the time zone database, which RFC 5545
    section 3.8.2.6 doesn't allow but some servers send, are converted to
    UTC.  The periods are sorted ascending, as that section recommends.

    DTSTART and DTEND are cut to the range in the same way, or added if
    missing.  A DURATION, which RFC 2445 allowed in a VFREEBUSY and RFC
    5545 doesn't, is replaced by DTEND, unless the range is open on both
    sides.  All other properties are kept.

    :param component: A VFREEBUSY component; it is not modified
    :param start: Start of the range, None to leave it open.  Dates and floating
        times are read in the time zone of the Python process.
    :param end: End of the range, as for start
    :return: A new VFREEBUSY component.  The values of the properties that are
        kept, and the subcomponents, are the same objects as in the original.
        The periods of a line have the same parameters object, as icalendar
        reads them.  A time with a TZID is read in that time zone, even if its
        datetime has another tzinfo, unless that is a datetime.timezone or named
        UTC.
    :raise ValueError: if the component can't be cut to the range: it isn't a
        VFREEBUSY, has FBTYPE as a property (Radicale 3.2.3 to 3.8.1 sends one
        VFREEBUSY per busy time like that), has a DTSTART, DTEND or FREEBUSY
        period which isn't in UTC, at a fixed offset or with a TZID from the
        time zone database, a FREEBUSY value which isn't a period or ends before
        it starts, or a duration of 24 hours or more after a time that isn't in
        UTC, as icalendar doesn't tell 24 hours from a day; or if it doesn't
        overlap the range, or the range doesn't end after it starts.
    """
    low, high = _bound(start, DT_MIN), _bound(end, DT_MAX)
    if low >= high:
        raise ValueError("the range doesn't end after it starts")
    if component.name != "VFREEBUSY":
        raise ValueError(f"a {component.name} is not a VFREEBUSY")
    if "FBTYPE" in component:
        raise ValueError("the VFREEBUSY has FBTYPE as a property")
    dtstart = _utc_property(component, "DTSTART")
    dtend = _utc_end(component)
    no_start = start is None and dtstart is None
    no_end = end is None and dtend is None
    dtstart, dtend = max(dtstart or low, low), min(dtend or high, high)
    if dtstart >= dtend:
        raise ValueError("the VFREEBUSY doesn't overlap the range")
    copies: dict[int, Parameters] = {}
    cut = [
        found
        for period in _periods(component)
        if (found := _cut_period(period, low, high, copies)) is not None
    ]
    cut.sort(key=lambda item: item[0])

    result = component.copy()
    result.pop("FREEBUSY", None)
    for name, value in result.items():
        result[name] = _copy(value)
    result.subcomponents = list(component.subcomponents)
    if start is not None or end is not None:
        result.pop("DURATION", None)
        for name, missing, value in (
            ("DTSTART", no_start, dtstart),
            ("DTEND", no_end, dtend),
        ):
            result.pop(name, None)
            if not missing:
                result.add(name, value)
    periods = [period for _, period in cut]
    if periods:
        ## one value on its own, as icalendar reads a single FREEBUSY line
        result["FREEBUSY"] = periods if len(periods) > 1 else periods[0]
    return result
