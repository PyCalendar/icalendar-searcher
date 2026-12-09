# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.4.0] - 2026-12-09

### Added

- **`in` operator** for `add_property_filter()`: It's now possible to do things like `add_property_filter("PRIORITY", range(1, 4), operator="in")` for the tasks with priority 1-3.  Not supported for `category`/`categories`.  Requested for the `select --priority` option of [plann](https://github.com/pycalendar/plann).

- **`UnusableCalendarData`** (a `ValueError`) is raised by `Searcher.sorting_value()` for a resource without a usable calendar component, instead of `StopIteration` or `AttributeError`.

- **`cut_freebusy()`** gives the part of a `VFREEBUSY` within a time range, with the `FREEBUSY` periods cut and sorted.  It's meant for [caldav](https://github.com/python-caldav/caldav), which asks the server for a wider range than the one wanted.  Discussed in https://github.com/python-caldav/caldav/pull/885

### Changed

- **Logging** goes through the module logger `icalendar_searcher.searcher` instead of the root logger, so its messages can be filtered or silenced on their own.

- Some bugs were traced to the recurring-ical-events library and fixed there; the minimum version is now bumped to the freshly released 3.10.0.

### Fixed

- **`filter` with `split_expanded` but without `expand`** would split recurrence sets with overridden occurrences.  Arguably `split_expanded=True` combined with `expand=False` is an error on the calling side, but anyway it's easy to fix this.

- **`Searcher.sort()`** failed on the whole list when one resource had malformed calendar data (like a bad `DUE`), no data, or only `VTIMEZONE` components.  Such resources are now placed last, in their original order.  Each malformed item is logged at debug level, a summary (per call) with a count on warning level.  A custom sort key that reads the calendar directly may still raise.  See https://github.com/pycalendar/icalendar-searcher/issues/33

- **`Searcher.sort()`** on a generator raised `AttributeError` when no sort keys were set.  It now accepts any iterable and always returns a list.

- **Case-insensitive** matching of `STATUS`, `TRIGGER;RELATED` and `RANGE=THISANDFUTURE`.  `STATUS:completed` is valid according to the RFC, but such a task was included on the pending tasks list.  `TRIGGER;RELATED=end` in an alarm would also be anchored on `DTSTART`.

- **Contains** had multiple issues where repeated properties (like COMMENT and ATTENDEE), GEO, RRULE and datetime-values could raise errors or give wrong results. ("contains" happens to be the default search operator - to mirror CalDAV search behaviour, so it's important it works correctly).

- **RRULE** filtering works now - a lot of effort went into this release to get correct filtering on RRULE, EXDATE and RDATE.

- Obscure corner case: an event with all occurrences masked by EXDATE is now filtered out from any search results.

- **VTODO time-range boundaries**: the VTODO table of RFC 4791 section 9.9 uses inclusive bounds that differ from row to row, and it differs from VEVENT.  Also, the task has extra timestamps that are used for tasks missing both DTSTART and DUE.  The rows are now evaluated as written in the RFC, except some corner cases waiting for an upstream bugfix.

- **VFREEBUSY time-range searches**: a time-range search over a `VFREEBUSY` component raised `TypeError` unless the component had both `DTSTART` and `DTEND`.  The boundaries as defined for VFREEBUSY in RFC 4791 section 9.9 were not followed.

- **`filter_calendar()` split recurrence sets**: each subcomponent was checked on its own, so a recurring master was expanded without its `RECURRENCE-ID` overrides.  A moved occurrence still matched at its original time, and with `expand=True` it was returned twice, at the old and the new time.  A master and its overrides are now checked together as one recurrence set, as `filter()` already did, and without `expand` a match returns the whole set, master included.  Same-UID components that do not form a valid recurrence set (several `VFREEBUSY`, a duplicated master) are still checked one by one.

- **Components without a `UID`** made `filter()` and `filter_calendar()` raise `KeyError`.

- **Sorting a calendar holding `VFREEBUSY` or `X-` components** raised `KeyError`, whatever the sort key.

- **Sorting components that lack the sort property** raised `TypeError` for text properties such as `SUMMARY`, for numbers such as `SEQUENCE`, and for any reversed sort key.  A missing property now sorts as a default value, documented in the README: a missing `DTSTART` first and a missing `DUE` last - also relative to dates before 1970 and after 2050, which used to sort on the wrong side of them.  A reversed text sort also put `ab` before `abc`; it now gives `abc`, `ab`.

- **Sorting by date-time ignored time zones**: values were compared by their wall-clock time, so 11:00 in Oslo sorted after 10:30 UTC.  They are now compared as instants, also for the `isnt_overdue` and `hasnt_started` sort keys.  Dates and floating times are read in the time zone of the Python process, as the time-range filters already do.

## [1.3.0] - 2026-10-21

This release contains mostly "nits" found while exercising corner cases in the caldav, plann and calendaring packages: handling of events with extreme dates, events with RDATE but without RRULE, and a `py.typed` marker for type checkers.  Searches without `start` or `end` now also find recurrences before 1970 and after 2038; a new `max_occurrences` parameter limits how many occurrences such a search expands.

### Added

- **`py.typed` marker** (PEP 561), so type checkers such as mypy use the package's type annotations instead of skipping it as untyped.  Self-requested in https://github.com/pycalendar/icalendar-searcher/issues/24

### Fixed

- **Searches without `start` or `end` only saw recurrences between 1970 and 2038**: an alarm search, or a search with only `start` or only `end`, missed occurrences outside that window, and a search starting after 2037 matched no occurrence at all.  Without `end`, a recurrence set is now expanded into at least `max_occurrences` occurrences, if it has that many, but not many more: from `start`, or without `start`, around the present time.  `max_occurrences` is a new `Searcher` parameter, defaulting to 1825 - five years of a daily event; `None` lifts the limit.  This also means a search without `start` or `end` no longer expands an event that recurs forever back to 1970 and up to 2038.  An alarm search without `end` is expanded up to the end of the alarm range instead.  A recurring component whose occurrences last longer than the whole `datetime` range is matched as it is instead of raising `OverflowError`.  Reported in https://github.com/pycalendar/icalendar-searcher/issues/23

- **`OverflowError` or `ValueError` on dates at the ends of the `datetime` range**: a search from `datetime.min` to `datetime.max` failed when the Python process was not in UTC, and a single component dated in year 1 or year 9999 (such as an all-day event on 9999-12-31) made every time-range or alarm search over its calendar fail.  Such searches now work, also with naive, date or pytz search bounds.  When a search reaches that close to the ends of the range, occurrences of a recurring event within about a day plus its duration of either end may be left out.  Reported in https://github.com/pycalendar/icalendar-searcher/issues/19

- **A recurrence set defined by `RDATE` alone was not treated as recurring**: only a component with `RRULE` counted as a recurrence master, although RFC 5545 builds the recurrence set from `RRULE` and `RDATE`.  `check_component()` raised `ValueError("Expected a valid recurrence set ...")` on an `RDATE`-only master with a `RECURRENCE-ID` override, so one such object broke every search over its calendar.  Without overrides it did not raise, but the `RDATE` occurrences were never expanded, so time-range and alarm searches, and expanded results, missed every occurrence after the first.  Both now work as they do for `RRULE`.  Found in a review of [calendaring](https://github.com/pycalendar/calendaring)

## [1.2.0] - 2026-10-14

### Added

- **`accent_sensitive` parameter** for `add_property_filter()` and `add_sort_key()`, independent of `case_sensitive`.  With `accent_sensitive=False`, "muller" matches "Müller".  It defaults to `True`, so existing searches are unaffected.  Under `Collation.UNICODE` and `Collation.LOCALE` the two parameters select the ICU collator strength (and `CASE_LEVEL`); under `Collation.SIMPLE` accents are folded by stripping combining marks after NFD decomposition.  What counts as an accent is locale-dependent - in `nb_NO`, "ø" and "å" are letters of their own - and the README now says so.  `get_equality_function()` is new in the `collation` module, and its three `get_*_function()` functions take `accent_sensitive` too.

### Fixed

- **Category filters and sorting added an empty `CATEGORIES` to the inspected component**: `check_component()` (with a `categories`/`category` filter, including `undef`) and `sorting_value()` (with a `categories` sort key) read icalendar's `component.categories` accessor, which inserts an empty `CATEGORIES` property when none exists and merges multiple `CATEGORIES` lines into one.  A client that searched for tasks without categories and then added one ended up saving two lines, `CATEGORIES:` and `CATEGORIES:foo` (seen with plann's interactive task review on top of python-caldav).  The categories are now read from the raw property, leaving the component untouched.  An empty `CATEGORIES:` line, as stored by such a client, now counts as no categories, so `undef` finds these tasks.

- **`contains` ignored `Collation.UNICODE` and `Collation.LOCALE`**: substring matching silently fell back to Python's `in` operator, so a `tr_TR` search for "istanbul" did not find "İstanbul", although `==` did.  `contains` and `!contains` now use ICU `StringSearch` with the same collator as `==`.  This also applies to case-sensitive searches, which no longer compare code points: for instance, ignorable characters such as soft hyphens are now skipped.

- **`==` and `!=` on `category`/`categories` ignored the collation**, comparing case only.  They now honour it like the other text properties.

## [1.1.0] - 2026-10-12

### Added

- **`!=` / `<>`, `!contains` and `def` operators** for `add_property_filter()`.  `!=` is the negation of `==` (`<>` is accepted and stored as `!=`), `!contains` the negation of `contains`.  Like the other value operators, both require the property to be defined - a component without the property does not match; `undef` covers that case.  For `categories` and `category` they negate the plural and singular matching rules respectively.  `def` is the inverse of `undef`.  The `add_property_filter()` docstring no longer lists unimplemented operators as if they worked.  Requested in https://github.com/python-caldav/caldav/issues/568

### Changed

- **License changed from AGPL-3.0-or-later to `GPL-3.0-or-later OR Apache-2.0`**, matching the python caldav library.  caldav has a hard dependency on this package, and an AGPL-only dependency would subject caldav users to AGPL terms, defeating caldav's Apache-2.0 option.  Releases up to 1.0.8 remain available under AGPL-3.0.

- **`add_property_filter()` refuses `None` as the value of a value operator** (`==`, `contains` and the negations) with `ValueError`.  It used to be stored as the text "None".

### Fixed

- **`==` never matched a property occurring more than once** (`COMMENT`, `ATTENDEE`, `CONTACT`, ...): such a component has a list of values, which was compared as a whole.  It now matches if any instance equals the value.

## [1.0.8] - 2026-10-12

### Changed

- **Requires icalendar >= 6.2.0**: with icalendar 6.1.x (the oldest version `recurring-ical-events` allows), importing icalendar-searcher failed with `ImportError`.

### Fixed

- **All-day events were matched in the time zone of the Python process**: dates (`VALUE=DATE`) and floating datetimes in a component were anchored to the process-local time zone, so the result of a time-range or alarm search depended on `TZ`.  An all-day event on Oct 11 matched a search for Oct 12 in Europe/Berlin when the process ran in UTC.  When the search range is timezone-aware, such values are now interpreted in the time zone of the search range.  Naive search ranges behave as before.  Note that caldav turns `date` search bounds into UTC midnights, so in such searches floating (naive) times in components are now read as UTC.  https://github.com/pycalendar/icalendar-searcher/issues/17

- **All-day journals only matched at midnight**: a `VJOURNAL` with a date `DTSTART` was treated as a single instant at the start of the day instead of spanning the whole day (RFC 4791 section 9.9), so a time-range search later that day did not find it.  Recurring all-day journals expanded by the search are not fixed yet.

## [1.0.7] - 2026-10-11

### Fixed

- **A matching property filter skipped all remaining property filters**: `check_component()` / `filter()` accepted a component as soon as one property filter matched with `contains` on `category`/`categories`, or with `==` on any property; filters added after it were never evaluated.  A search with a category filter followed by a summary filter returned every item in that category regardless of summary.  All property filters are now required to match.

## [1.0.6] - 2026-05-29

### Fixed

- **Recurrence sets with master in non-first position were rejected**: RFC 5545 does not mandate that the master VEVENT (carrying `RRULE`) appears first in a VCALENDAR.  Some CalDAV servers (notably `calendar.mail.ru`) emit override VEVENTs (with `RECURRENCE-ID`) before the master.  The previous validation assumed `components[0]` was always the master and raised `ValueError` for any other ordering, which caused `caldav._filter_search_results` to silently drop all expanded recurring instances.  The master is now located by content (has `RRULE`, no `RECURRENCE-ID`) regardless of position, and the list is reordered so it sits at index 0 for downstream expansion.  Also reduced duplicated error-check code in the same function.

- **`check_component()` mutated `self` on every call**: The method resolved `None` fields (`include_completed`, `todo`, `event`, `journal`) and normalised `start`/`end`/`alarm_start`/`alarm_end` date objects to datetimes by writing back to `self`.  This made a `Searcher` instance stateful: calling `check_component()` twice could produce different results, and reusing a `Searcher` across multiple search operations (e.g. in the python-caldav library) could silently change behaviour after the first call.  All these values are now computed as local variables inside `check_component()` and threaded to the internal filter methods via new keyword parameters (`_start`, `_end`, `_alarm_start`, `_alarm_end`, `_include_completed`), keeping `self` immutable throughout.  (Triggered by https://github.com/python-caldav/caldav/issues/650)

- **VTODO with only `COMPLETED` (no `DTSTART`/`DUE`/`CREATED`) crashed on time-range search**: A time-range filter on a `VTODO` that has `COMPLETED` but no `DTSTART`, `DUE`, or `CREATED` would crash.  The RFC 4791 §9.9 matrix was also re-read and the implementation now correctly handles all VTODO timestamp combinations: a task with only `CREATED` is treated as open-ended (matches any search interval ending after `CREATED`); a task with only `COMPLETED` is treated as a point event; and a task with both `CREATED` and `COMPLETED` uses them as the time bounds when no `DTSTART`/`DUE` is present.

## [1.0.5] - 2026-02-19

### Changes

Replace Poetry with Hatch.  Version 1.0.4 never got as far as pypi due to a silly lock file problem.

## [1.0.4] - 2026-02-19

### Fixed

- **`undef` filter for CATEGORIES was broken with icalendar >= 6.x**: `icalendar` 6.x provides a default empty `vCategory` object for the `CATEGORIES` property even when it is not explicitly present in the iCalendar data, making `"categories" in component` always return `True`.  This caused searches like `no_category=True` (or `add_property_filter("categories", ..., operator="undef")`) to incorrectly filter out *all* events instead of only those that actually have categories.  Fixed by checking the computed category set (empty → not defined) rather than the unreliable `in` test.

- **`undef` filter for DTEND was broken for recurring all-day events**: `recurring_ical_events` adds a computed `DTEND = DTSTART + 1 day` to individual occurrences of all-day recurring events, even when the master event does not have an explicit `DTEND`.  This caused searches for events without `DTEND` (e.g. `no_dtend=True`) to incorrectly filter out recurring all-day events.  Fixed by skipping `undef` checks when filtering expanded recurrence occurrences whose master element has already passed the `undef` check.

## [1.0.3] - 2025-11-30

### Fixed

Support for RFC7986-style CATEGORIES split over multiple lines.  https://github.com/pycalendar/icalendar-searcher/issues/6
- The sort method did not handle lists very well.  In particular, RFC 7986 section 5.6 defines that the categories field may be split over multiple lines in the icalendar object, this could cause an exception to be raised.  Now lists are sorted and converted to a comma-separated string prior to sorting.
- The filter method would also run into problems, it has also been fixed

## [1.0.0] - 2025-11-27

### Added
- **`filter()` method**: Implemented filtering for lists of Calendar/Component objects
  - Accepts `list[Calendar | Component]` as input
  - Optional `split_expanded` parameter for splitting expanded recurrences into separate Calendar objects
  - Returns new list without modifying input (immutability guarantee)
  - Preserves Calendar properties and VTIMEZONE components
  - Applies all configured property filters and component type filters
  - Handles recurrence expansion when `self.expand` is True
  - Deep copies all returned objects for safety

- **`sort()` method**: Implemented sorting for lists of components/calendars
  - Accepts `list[Component | CalendarObjectResource]` as input
  - Returns new sorted list without modifying input
  - Uses configured sort keys (via `add_sort_key()`)
  - Supports multiple sort keys with proper precedence
  - Supports case-sensitive/case-insensitive sorting
  - Supports reversed sorting
  - Handles Calendar, Component, and CalendarObjectResource objects

- **`filter_calendar()` method**: Implemented filtering of subcomponents within a Calendar object
  - Filters all subcomponents (events/todos/journals) within a single Calendar
  - Returns new Calendar with only matching subcomponents, or None if no matches
  - Preserves VTIMEZONE components
  - Preserves all Calendar-level properties
  - Handles recurrence expansion when `self.expand` is True
  - Deep copies to ensure immutability

- **`sort_calendar()` method**: Implemented sorting of subcomponents within a Calendar object
  - Sorts all subcomponents (events/todos/journals) within a single Calendar
  - Preserves VTIMEZONE components in their original position
  - Returns new Calendar without modifying input
  - Preserves all Calendar-level properties
  - Deep copies to ensure immutability

- **Comprehensive test suites**:
  - 15 tests for `filter()` method covering filtering, expansion, splitting, and edge cases
  - 5 tests for `filter_calendar()` method covering basic filtering, no matches, timezones, expansion, and mixed types
  - 12 tests for `sort()` and `sort_calendar()` methods covering various sorting scenarios

### Changed
- **Core functionality now complete**: The library's main methods (`filter()`, `filter_calendar()`, `sort()`, `sort_calendar()`) are now fully implemented and no longer stubs
- **README updated**: Added usage examples for `filter()` and `sort()` methods, updated status section to reflect completion of core functionality

### Notes
- This is the first stable 1.0 release
- The API is considered stable and will follow semantic versioning going forward
- Breaking changes in future versions will require a major version bump (2.0, 3.0, etc.)

## [0.5.0] - 2025-11-26

### Changed
- **BREAKING: Collation system redesigned**: Simplified collation architecture to use three collation strategies (SIMPLE, UNICODE, LOCALE), each supporting a `case_sensitive` parameter
  - Removed `Collation.BINARY` - use `Collation.SIMPLE` with `case_sensitive=True` instead
  - Removed `Collation.CASE_INSENSITIVE` - use `Collation.SIMPLE` with `case_sensitive=False` instead
  - All collation strategies (SIMPLE, UNICODE, LOCALE) now accept `case_sensitive` boolean parameter
  - UNICODE and LOCALE collations can now be case-sensitive or case-insensitive
  - PyICU collator strength is configured based on `case_sensitive` parameter (TERTIARY for case-sensitive, SECONDARY for case-insensitive)

### Migration Guide
- Replace `collation=Collation.BINARY` with `collation=Collation.SIMPLE, case_sensitive=True`
- Replace `collation=Collation.CASE_INSENSITIVE` with `collation=Collation.SIMPLE, case_sensitive=False`
- UNICODE/LOCALE collations now require explicit `case_sensitive` parameter if you want case-sensitive behavior

## [0.4.1] - 2025-11-26

### Added
- **UNICODE and LOCALE collation support for "==" operator**: The == operator now properly supports UNICODE and LOCALE collations using ICU sort key comparison. Previously only BINARY and CASE_INSENSITIVE collations were supported for exact match operations.

### Fixed
- PyICU-based tests now pass in CI environments where PyICU is installed

## [0.3.1] - 2025-11-26

Some wheel files etc that shouldn't be in the repository has accidentally been added.  Either I've done some silly mistake while sleeping, or perhaps it was a mistake giving the AI access to my computer.

## [0.3.0] - 2025-11-26

Categories are a mess.  I've tried to make a predictable behaviour by making a distinction between `categories` (handling the property filter value as a list that should match or be a subset of the event category set)  and `category` (handling the property filter value as a string that should match towards at least one of the categories in the event).

### Added
- **"category" (singular) property filter**: New virtual property for substring matching within category names
  - `"category"` with "contains" operator does substring matching (e.g., "out" matches "outdoor")
  - `"category"` with "==" operator matches if value exactly equals at least one category name
  - Commas in filter values are treated as literal characters, not split into multiple categories
  - Complements existing `"categories"` (plural) which does exact category name matching

### Fixed
- Category filtering now properly respects collation settings for case-insensitive matching
- Category "contains" operator now correctly checks for subset (exact category names) rather than substring matching
- Category "==" operator now properly supports case-insensitive exact matching
- Text properties with "==" operator now support case-insensitive comparison when `case_sensitive=False`
- Category preprocessing now correctly handles tuples with comma-separated strings

## [0.2.0] - 2025-11-24

Text filtering can be done both case-sensitive and case-insensitive - we need to support both of them.  And we also may need to support various collations.  DISCLAIMER: While I could easily add case insensitive/sensitive filtering myself, as soon as collations was tossed into the equation I considered the AI could do it better and faster than me.  So 0.2.0 is AI-generated code, but curated by a human.

### Added
- **Collation support for text searches and sorting**: Added comprehensive support for both case-sensitive and case-insensitive text comparisons
  - New `case_sensitive` parameter in `add_property_filter()` and `add_sort_key()` methods for simple API
  - New `Collation` enum for power users with support for `BINARY`, `CASE_INSENSITIVE`, `UNICODE`, and `LOCALE` collation strategies
  - Optional PyICU integration for advanced Unicode and locale-aware collation (install with `pip install 'icalendar-searcher[collation]'`)
  - Collation support for all text properties (SUMMARY, LOCATION, DESCRIPTION, etc.)
  - Collation support for CATEGORIES property with special handling
  - Graceful fallback when PyICU is not installed

### Changed
- **BREAKING**: Default text search behavior is now case-sensitive (was case-insensitive)
- Category searches are now case-sensitive by default (was implicitly case-sensitive, now explicit)

### Fixed
- Improved type handling in property filters to correctly distinguish between text properties and other types

## [0.1.10] - Previous Release

[1.4.0]: https://github.com/pycalendar/icalendar-searcher/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/pycalendar/icalendar-searcher/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/pycalendar/icalendar-searcher/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/pycalendar/icalendar-searcher/compare/v1.0.8...v1.1.0
[1.0.8]: https://github.com/pycalendar/icalendar-searcher/compare/v1.0.7...v1.0.8
[1.0.7]: https://github.com/pycalendar/icalendar-searcher/compare/v1.0.6...v1.0.7
[1.0.6]: https://github.com/pycalendar/icalendar-searcher/compare/v1.0.5...v1.0.6
[1.0.5]: https://github.com/pycalendar/icalendar-searcher/compare/v1.0.4...v1.0.5
[1.0.4]: https://github.com/pycalendar/icalendar-searcher/compare/v1.0.3...v1.0.4
[1.0.3]: https://github.com/pycalendar/icalendar-searcher/compare/v1.0.0...v1.0.3
[1.0.0]: https://github.com/pycalendar/icalendar-searcher/compare/v0.5.0...v1.0.0
[0.5.0]: https://github.com/pycalendar/icalendar-searcher/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/pycalendar/icalendar-searcher/compare/v0.3.1...v0.4.1
[0.3.1]: https://github.com/pycalendar/icalendar-searcher/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/pycalendar/icalendar-searcher/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/pycalendar/icalendar-searcher/compare/v0.1.10...v0.2.0
[0.1.10]: https://github.com/pycalendar/icalendar-searcher/commits/v0.1.10
