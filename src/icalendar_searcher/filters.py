"""Filtering logic for icalendar components."""

from collections.abc import Callable
from datetime import date, datetime, timedelta, tzinfo
from typing import Any

from icalendar import Component, error
from icalendar.prop import vPeriod, vText

from . import comma_list
from .collation import Collation, get_collation_function, get_equality_function
from .freebusy import _utc_period
from .utils import DT_MAX, DT_MIN, NEGATED_OPERATORS, _normalize_dt, _shift


def _component_end(component: Component) -> date | datetime:
    """``component.end``, or the end of the datetime range that icalendar's
    DTSTART + DURATION overflowed past."""
    try:
        return component.end
    except OverflowError:
        duration = component.get("DURATION")
        return DT_MIN if duration is not None and duration.dt < timedelta(0) else DT_MAX


def _vtodo_overlaps(
    component: Component,
    dtstart: datetime | None,
    due: datetime | None,
    start: datetime,
    end: datetime,
    tz: tzinfo | None,
) -> bool:
    """The VTODO table of RFC4791 section 9.9, row by row.

    :param dtstart: normalised DTSTART, or None
    :param due: normalised DUE, or DTSTART+DURATION, or None
    :param start: lower bound of the search range (``DT_MIN`` if open)
    :param end: upper bound of the search range (``DT_MAX`` if open)
    """
    if "DUE" not in component and "DURATION" not in component:
        ## icalendar reports an end (== DTSTART) even when there is none.
        due = None
    if dtstart and due:
        ## I always considered due to be equivalent with dtstart + duration,
        ## but the 9.9-table has a boundary asymmetry between duration and
        ## due
        if "DURATION" in component:
            return start <= due and (end > dtstart or end >= due)
        return (start < due or start <= dtstart) and (end > dtstart or end >= due)
    if dtstart:
        return start <= dtstart and end > dtstart
    if due:
        return start < due and end >= due
    created = _normalize_dt(component["CREATED"].dt, tz) if "CREATED" in component else None
    completed = _normalize_dt(component["COMPLETED"].dt, tz) if "COMPLETED" in component else None
    if created and completed:
        return (start <= created or start <= completed) and (end >= created or end >= completed)
    if completed:
        return start <= completed and end >= completed
    if created:
        return end > created
    return True


def _vfreebusy_overlaps(
    component: Component, start: datetime, end: datetime, tz: tzinfo | None
) -> bool:
    """The VFREEBUSY table of RFC4791 section 9.9.

    DURATION is ignored, as the RFC says, and the FREEBUSY periods are
    only looked at when DTSTART or DTEND is missing.

    :param start: lower bound of the search range (``DT_MIN`` if open)
    :param end: upper bound of the search range (``DT_MAX`` if open)
    """
    if "DTSTART" in component and "DTEND" in component:
        dtstart = _normalize_dt(component["DTSTART"].dt, tz)
        dtend = _normalize_dt(component["DTEND"].dt, tz)
        return start <= dtend and end > dtstart
    periods = component.get("FREEBUSY", [])
    if not isinstance(periods, list):
        periods = [periods]
    return any(start < pend and end > pstart for pstart, pend in (_period(p, tz) for p in periods))


def _period(period: vPeriod, tz: tzinfo | None) -> tuple[datetime, datetime]:
    """A FREEBUSY period as cut_freebusy() reads it, or as icalendar does if that raises"""
    try:
        return _utc_period(period)
    except ValueError:
        return _normalize_dt(period.start, tz), _normalize_dt(period.end, tz)


class FilterMixin:
    """Mixin class providing filtering methods for calendar components.

    This class is meant to be mixed into the Searcher dataclass.
    It expects the following attributes to be available on self:
    - start, end: datetime range filters
    - alarm_start, alarm_end: alarm range filters
    - include_completed: bool for filtering completed todos
    - _property_filters: dict of property filters
    - _property_operator: dict of property operators
    - _property_collation: dict of property collations
    - _property_locale: dict of property locales
    - _property_case_sensitive, _property_accent_sensitive: dicts of bools
    """

    def _check_range(
        self,
        component: Component,
        _start: datetime | None = None,
        _end: datetime | None = None,
        _tz: tzinfo | None = None,
    ) -> bool:
        """Check if a component falls within the time range specified by self.start and self.end.

        Implements RFC4791 section 9.9 time-range filtering logic for VEVENT, VTODO,
        VJOURNAL and VFREEBUSY.

        :param component: A single calendar component (VEVENT, VTODO, or VJOURNAL)
        :param _start: Effective start datetime (defaults to self.start).  Pass a pre-normalised
            value from check_component() to avoid mutating self.
        :param _end: Effective end datetime (defaults to self.end).  See _start.
        :param _tz: Time zone for interpreting dates and floating datetimes in the component
            (defaults to the time zone of the Python process).
        :return: True if the component matches the time range, False otherwise
        """
        ## Resolve effective values — callers may pass pre-computed normalised datetimes
        ## so that self is not mutated during filtering.
        start = _start if _start is not None else self.start
        end = _end if _end is not None else self.end
        comp_name = component.name

        if comp_name == "VFREEBUSY":
            return _vfreebusy_overlaps(
                component,
                _normalize_dt(start or DT_MIN, _tz),
                _normalize_dt(end or DT_MAX, _tz),
                _tz,
            )

        ## The logic below should correspond neatly with RFC4791 section 9.9

        ## fetch comp_end and comp_start
        ## note that comp_end is DTSTART + DURATION if DURATION is given.
        ## note that for tasks, comp_end is set to DUE
        ## This logic is all handled by the start/end properties in the
        ## icalendar library, and makes the logic here less complex

        try:
            comp_end = _normalize_dt(_component_end(component), _tz)
        except error.IncompleteComponent:
            comp_end = None

        try:
            comp_start = _normalize_dt(component.start, _tz)
        except error.IncompleteComponent:
            if component.name == "VEVENT":
                ## for events, DTSTART is mandatory
                raise
            comp_start = None

        ## For a VEVENT without DTEND or DURATION, component.end already
        ## gives zero duration for a datetime DTSTART and one day for a
        ## date DTSTART (RFC 5545 section 3.6.1), so comp_end is always set.

        if comp_name == "VTODO":
            ## RFC4791 section 9.9 has a table for VTODO with *inclusive*
            ## bounds that differ from row to row, so the rows are evaluated
            ## literally rather than reduced to the VEVENT form.
            return _vtodo_overlaps(
                component,
                comp_start,
                comp_end,
                _normalize_dt(start or DT_MIN, _tz),
                _normalize_dt(end or DT_MAX, _tz),
                _tz,
            )

        elif comp_name == "VJOURNAL":
            if not comp_start:
                ## Journal without DTSTART doesn't match time ranges
                return False
            ## comp_start is normalised to a datetime, so look at the raw
            ## DTSTART: a date means the journal spans that whole day
            raw_start = component.start
            if isinstance(raw_start, datetime):
                comp_end = comp_start
            else:
                comp_end = _normalize_dt(_shift(raw_start, timedelta(days=1)), _tz)

        if comp_start == comp_end:
            ## Now the match requirement is start <= comp_end
            ## while otherwise the match requirement is start < comp_end
            ## minor detail, we'll work around it:
            comp_end = _shift(comp_end, timedelta(seconds=1))

        ## After the logic above, all rows in the matrix boils down to
        ## this: (we could reduce it even more by defaulting
        ## start and end to DATE_MIN_DT etc)
        if start and end and comp_end:
            return start < comp_end and end > comp_start
        elif end:
            return end > comp_start
        elif start and comp_end:
            return start < comp_end
        return True

    def _check_completed_filter(
        self,
        component: Component,
        _include_completed: bool | None = None,
    ) -> bool:
        """Check if a component should be included based on the include_completed filter.

        :param component: A single calendar component
        :param _include_completed: Effective value (defaults to self.include_completed).  Pass a
            pre-resolved value from check_component() to avoid mutating self.
        :return: True if the component should be included, False if it should be filtered out
        """
        include_completed = (
            _include_completed if _include_completed is not None else self.include_completed
        )
        if include_completed:
            return True

        ## If include_completed is False, exclude completed/cancelled VTODOs
        ## Include everything that is not a VTODO, or VTODOs that are not completed/cancelled
        if component.name != "VTODO":
            return True

        ## For VTODOs, exclude if STATUS is COMPLETED or CANCELLED, or if COMPLETED property is set
        status = component.get("STATUS", "NEEDS-ACTION")
        if isinstance(status, str) and status.upper() in ("COMPLETED", "CANCELLED"):
            return False
        if "COMPLETED" in component:
            return False

        return True

    ## DISCLAIMER: partly AI-generated code.  Refactored a bit by human hands
    ## Should be refactored more, there is quite some code duplication here.
    ## Code duplication is bad, IMO.
    def _check_property_filters(
        self, component: Component, skip_undef: bool = False, skip_rrule: bool = False
    ) -> bool:
        """Check if a component matches all property filters.

        :param component: A single calendar component
        :param skip_undef: If True, skip ``undef`` operator checks.  Used when
            filtering expanded recurrence occurrences whose base element has
            already passed the undef check.  Libraries like
            ``recurring_ical_events`` may add computed properties (e.g. DTEND)
            to individual occurrences even when the master event does not have
            them explicitly, which would otherwise cause false negatives.
        :return: True if the component matches all property filters, False otherwise
        """
        for key, operator in self._property_operator.items():
            if skip_rrule and key in ("rrule", "rdate", "exdate"):
                continue
            if not self._check_property_filter(component, key, operator, skip_undef):
                return False
        return True

    def _check_property_filter(
        self, component: Component, key: str, operator: str, skip_undef: bool = False
    ) -> bool:
        """Check if a component matches a single property filter.

        Every ``return`` in here concerns this one filter only;
        :meth:`_check_property_filters` combines the results.
        """
        filter_value = self._property_filters.get(key)

        # Get collation settings for this property
        collation = self._property_collation.get(key, Collation.SIMPLE)
        locale = self._property_locale.get(key)
        case_sensitive = self._property_case_sensitive.get(key, True)
        accent_sensitive = self._property_accent_sensitive.get(key, True)

        ## Comma-token-list properties (CATEGORIES; see comma_list.py) carry
        ## their own plural/singular matching semantics.  Delegate the whole
        ## per-key decision so that logic lives in exactly one place.
        if comma_list.is_comma_list_key(key):
            if operator == "undef" and skip_undef:
                ## See the skip_undef note below.
                return True
            matched = comma_list.matches(
                key,
                operator,
                filter_value,
                component,
                collation=collation,
                case_sensitive=case_sensitive,
                locale=locale,
                accent_sensitive=accent_sensitive,
            )
            return matched

        comp_key = key
        comp_value = component.get(comp_key)
        if operator in NEGATED_OPERATORS:
            positive = NEGATED_OPERATORS[operator]
            return comp_key in component and not self._check_property_filter(
                component, key, positive
            )
        if operator == "def":
            return comp_key in component
        if operator == "undef":
            if skip_undef:
                ## The base (master) element of this recurrence set already
                ## passed the undef check.  Expanded occurrences may have
                ## this property added as a computed value by
                ## recurring_ical_events (e.g. DTEND for all-day events), so
                ## we skip the check here to avoid false negatives.
                return True
            ## Property should NOT be defined
            if comp_key in component:
                return False
        elif operator == "contains":
            ## TODO: Does the to_str below really make sense?
            ## 1) I have a feeling this logic belongs somewhere upstream
            ## 2) Arguably, it doesn't make sense to do substring matching on
            ##    non-string properties, we should rather raise an error
            ##    when building the searcher object
            ## TODO: to_str1 should be renamed to_str and to_str below should be
            ##    removed, as soon as the upstream issue https://github.com/PyCalendar/icalendar/issues/582 is fixed
            def to_str1(vobj: Any) -> str | bytes:
                """
                Turns an object into a string
                1) We cannot use .to_ical() on vText as it will add escape-sequences
                2) We cannot use str() on non-vText as it will do a repr()
                """
                if isinstance(vobj, str):
                    ## vText is a str instance
                    ## make sure to return a clean str
                    return str(vobj)
                return vobj.to_ical()

            def to_str(vobj: Any) -> str:
                ret = to_str1(vobj)
                if hasattr(ret, "decode"):
                    ret = ret.decode()
                return ret

            ## Property should contain the filter value (substring match)
            if comp_key not in component:
                return False

            ## Convert to string for substring matching
            filter_str = to_str(filter_value)

            # Use collation function for text matching
            collation_fn = get_collation_function(
                collation, case_sensitive, locale, accent_sensitive
            )
            if not isinstance(comp_value, list):
                comp_value = [comp_value]
            return any(
                collation_fn(filter_str, to_str(single_comp_value))
                for single_comp_value in comp_value
            )
        elif operator in ("==", "in"):
            ## Property should exactly match the filter value, or for
            ## "in", one of the filter values
            if comp_key not in component:
                return False

            ## A property occurring more than once (COMMENT, ATTENDEE)
            ## comes back as a list; it matches if any instance does.
            instances = comp_value if isinstance(comp_value, list) else [comp_value]
            wanted = filter_value if operator == "in" else (filter_value,)
            text_equal = get_equality_function(collation, case_sensitive, locale, accent_sensitive)
            return any(
                self._values_equal(value, want, text_equal)
                for value in instances
                for want in wanted
            )
        else:
            ## This shouldn't happen as add_property_filter validates operators
            raise NotImplementedError(f"Operator {operator} not implemented")
        return True

    @staticmethod
    def _values_equal(
        comp_value: Any,
        filter_value: Any,
        text_equal: Callable[[str, str], bool],
    ) -> bool:
        """The ``==`` comparison of one property instance."""
        ## Compare the values This is tricky, as the values
        ## may have different types.  TODO: we should add more
        ## logic for the different property types.  Maybe get
        ## it into the icalendar library.
        if comp_value == filter_value:
            return True
        if isinstance(filter_value, str) and isinstance(comp_value, set):
            return filter_value in comp_value

        # For text properties, use collation for exact match comparison
        if isinstance(filter_value, (str, vText)) and isinstance(comp_value, (str, vText)):
            return text_equal(str(comp_value), str(filter_value))

        return False

    ## DISCLAIMER: Mostly AI-generated code, with a touch of human polishing
    ## and bugfixing. Alarms are a bit complex.
    def _check_alarm_range(
        self,
        component: Component,
        _alarm_start: datetime | None = None,
        _alarm_end: datetime | None = None,
        _tz: tzinfo | None = None,
    ) -> bool:
        """Check if a component has alarms that fire within the alarm time range.

        Implements RFC 4791 section 9.9 alarm time-range filtering.

        :param component: A single calendar component (VEVENT, VTODO, or VJOURNAL)
        :param _alarm_start: Effective alarm start (defaults to self.alarm_start).  Pass a
            pre-normalised value from check_component() to avoid mutating self.
        :param _alarm_end: Effective alarm end (defaults to self.alarm_end).  See _alarm_start.
        :param _tz: Time zone for interpreting dates and floating datetimes in the component
            (defaults to the time zone of the Python process).
        :return: True if any alarm fires within the alarm range, False otherwise
        """
        from datetime import timedelta

        ## Resolve effective values — callers may pass pre-computed normalised datetimes
        alarm_start = _alarm_start if _alarm_start is not None else self.alarm_start
        alarm_end = _alarm_end if _alarm_end is not None else self.alarm_end

        ## Get all VALARM subcomponents
        alarms = [x for x in component.subcomponents if x.name == "VALARM"]

        if not alarms:
            ## No alarms - doesn't match alarm search
            return False

        ## Get component start/end for relative trigger calculations
        ## Use try/except because .start/.end may raise IncompleteComponent
        comp_start = None
        comp_end = None
        try:
            comp_start = _normalize_dt(component.start, _tz)
        except error.IncompleteComponent:
            pass
        try:
            comp_end = _normalize_dt(_component_end(component), _tz)
        except error.IncompleteComponent:
            pass

        ## For each alarm, calculate when it fires
        for alarm in alarms:
            if "TRIGGER" not in alarm:
                continue

            trigger = alarm["TRIGGER"]

            ## The icalendar library stores trigger values in .dt attribute
            ## which can be either datetime (absolute) or timedelta (relative)
            if not hasattr(trigger, "dt"):
                continue

            trigger_value = trigger.dt

            ## Check if trigger is absolute (datetime) or relative (timedelta)
            if isinstance(trigger_value, timedelta):
                ## Relative trigger - timedelta from start or end
                trigger_delta = trigger_value

                ## Check TRIGGER's RELATED parameter (default is START)
                related = "START"  # Default per RFC 5545
                if hasattr(trigger, "params") and "RELATED" in trigger.params:
                    related = trigger.params["RELATED"]
                    if isinstance(related, str):
                        related = related.upper()

                ## Calculate alarm time based on RELATED and component type
                if related == "END" and comp_end:
                    alarm_time = _shift(comp_end, trigger_delta)
                elif comp_start:
                    alarm_time = _shift(comp_start, trigger_delta)
                else:
                    ## No start, end, or due to relate to
                    continue
            else:
                ## Absolute trigger - direct datetime
                alarm_time = _normalize_dt(trigger_value, _tz)

            ## Check for REPEAT and DURATION (repeating alarms/snooze functionality)
            ## Check all repetitions, not just the first alarm
            if "REPEAT" in alarm and "DURATION" in alarm:
                repeat_count = alarm["REPEAT"]
                duration = alarm["DURATION"].dt if hasattr(alarm["DURATION"], "dt") else None

                if duration:
                    ## Check each repetition
                    for i in range(int(repeat_count) + 1):
                        repeat_time = _shift(alarm_time, duration * i)
                        ## Check if this repetition fires within the alarm range
                        if alarm_start and alarm_end:
                            if alarm_start <= repeat_time < alarm_end:
                                return True
                        elif alarm_start:
                            if repeat_time >= alarm_start:
                                return True
                        elif alarm_end:
                            if repeat_time < alarm_end:
                                return True
                    ## None of the repetitions matched
                    continue

            ## Check if this alarm (first occurrence) fires within the alarm range
            if alarm_start and alarm_end:
                if alarm_start <= alarm_time < alarm_end:
                    return True
            elif alarm_start:
                if alarm_time >= alarm_start:
                    return True
            elif alarm_end:
                if alarm_time < alarm_end:
                    return True

        return False
