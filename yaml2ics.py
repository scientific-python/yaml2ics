"""
yaml2ics
========

CLI to convert yaml into ics.
"""

import datetime
import os
import sys
import zoneinfo

import dateutil
import dateutil.rrule
import ics
import yaml
from dateutil.tz import gettz as _gettz

interval_type = {
    "seconds": dateutil.rrule.SECONDLY,
    "minutes": dateutil.rrule.MINUTELY,
    "hours": dateutil.rrule.HOURLY,
    "days": dateutil.rrule.DAILY,
    "weeks": dateutil.rrule.WEEKLY,
    "months": dateutil.rrule.MONTHLY,
    "years": dateutil.rrule.YEARLY,
}


def utcnow():
    return datetime.datetime.now(datetime.UTC).replace(tzinfo=dateutil.tz.UTC)


def gettz(tzname: str) -> datetime.tzinfo:
    # Run this to ensure the timezone is valid IANA name
    zoneinfo.ZoneInfo(tzname)
    return _gettz(tzname)


def _localize(value: datetime.date, tz: datetime.tzinfo) -> datetime.datetime:
    """Return `value` as a datetime in `tz`; dates map to midnight."""
    if not isinstance(value, datetime.datetime):
        value = datetime.datetime.combine(value, datetime.time())
    if value.tzinfo is None:
        value = value.replace(tzinfo=tz)
    return value


def _format_dates(event: ics.Event, values: set) -> list[str]:
    """Format EXDATE / RDATE values: DATEs for all-day events, else UTC DATE-TIMEs."""
    if event.all_day:
        return sorted(v.strftime("%Y%m%d") for v in values)
    return sorted(
        v.astimezone(dateutil.tz.UTC).strftime("%Y%m%dT%H%M%SZ") for v in values
    )


def _as_date(value: datetime.date) -> datetime.date:
    return value.date() if isinstance(value, datetime.datetime) else value


def _until(event: ics.Event, value: datetime.date) -> datetime.datetime:
    """Return the last moment at which an occurrence may start (inclusive).

    For all-day events, this is the given day.  For timed events, a date
    includes the whole day, and a datetime is used as given; both are read
    in the event timezone, unless the datetime has an offset.
    """
    if event.all_day:
        return _localize(_as_date(value), None)
    tz = event.begin.tzinfo
    if isinstance(value, datetime.datetime):
        return _localize(value, tz)
    return datetime.datetime.combine(value, datetime.time(23, 59, 59), tzinfo=tz)


def _exclusion_dates(
    event: ics.Event, occurrences: dateutil.rrule.rrule, dates: list
) -> list[str]:
    """Return the EXDATE values for the `except_on` entries.

    A datetime selects the occurrence at that moment.  A date selects every
    occurrence on that day, in the event timezone.  `occurrences` is a
    dateutil rule that calculates the event's occurrences (in the event
    timezone).

    Raises RuntimeError if an entry matches no occurrence.
    """

    def no_match(value):
        return RuntimeError(
            f"Error: except_on entry `{value}` does not match any occurrence "
            f"of event `{event.summary}`"
        )

    if event.all_day:
        days = {_as_date(d) for d in dates}
        for day in days:
            midnight = _localize(day, None)
            if not occurrences.between(midnight, midnight, inc=True):
                raise no_match(day)
        return _format_dates(event, days)

    tz = event.begin.tzinfo
    instants = set()
    for d in dates:
        if isinstance(d, datetime.datetime):
            instant = _localize(d, tz)
            matches = occurrences.between(instant, instant, inc=True)
        else:
            day_start = _localize(d, tz)
            day_end = day_start + datetime.timedelta(days=1)
            matches = [
                o
                for o in occurrences.between(day_start, day_end, inc=True)
                if o.astimezone(tz).date() == d
            ]
        if not matches:
            raise no_match(d)
        instants.update(matches)
    return _format_dates(event, instants)


def _addition_dates(event: ics.Event, dates: list) -> list[str]:
    """Return the RDATE values for the `also_on` entries.

    A datetime adds an occurrence at that moment.  A date adds an occurrence
    at the event's start time on that day, in the event timezone.
    """
    if event.all_day:
        return _format_dates(event, {_as_date(d) for d in dates})

    begin = event.begin
    tz = begin.tzinfo
    instants = {
        _localize(d, tz)
        if isinstance(d, datetime.datetime)
        else datetime.datetime.combine(d, begin.time(), tzinfo=tz)
        for d in dates
    }
    return _format_dates(event, instants)


# See RFC 5545, 3.8.5 Recurrence Component Properties
def add_recurrence_property(event: ics.Event, property_name: str, dates: list[str]):
    if not dates:
        return
    params = {"VALUE": ["DATE"]} if event.all_day else {}
    event.extra.append(
        ics.ContentLine(name=property_name, params=params, value=",".join(dates))
    )


def event_from_yaml(event_yaml: dict, tz: datetime.tzinfo = None) -> ics.Event:
    d = event_yaml
    repeat = d.pop("repeat", None)
    ics_custom = d.pop("ics", None)

    if tz is None:
        tz = dateutil.tz.UTC

    if "timezone" in d:
        tzname = d.pop("timezone")
        tz = gettz(tzname)

    # Strip all string values, since they often end on `\n`
    for key in d:
        d[key] = d[key].strip() if isinstance(d[key], str) else d[key]

    # A date without a time, or a time without an end, gives an all-day event
    all_day = not isinstance(d.get("begin"), datetime.datetime) or not (
        "duration" in d or "end" in d
    )

    if all_day and "end" in d:
        if isinstance(d["end"], datetime.datetime):
            raise RuntimeError(
                "Error: all-day event (begin is a date) must have a date as end"
            )
        # `end` is the last day of the event; DTEND is the day after it
        d["end"] = d["end"] + datetime.timedelta(days=1)

    # See https://icspy.readthedocs.io/en/stable/api.html#event
    #
    # Keywords:
    # name, begin, end, duration, uid, description, created, last_modified,
    # location, url, transparent, alarms, attendees, categories, status,
    # organizer, geo, classification
    event = ics.Event(**d)

    event.dtstamp = utcnow()
    if tz and event.floating and not event.all_day:
        event.replace_timezone(tz)

    # At this point, we are sure that our event has a timezone
    # Either it was set in the YAML file under `timezone: ...`,
    # or it was inferred from event start time.
    tz = event.timespan.begin_time.tzinfo

    if not tz:
        tz = dateutil.tz.UTC

    if all_day and "duration" in d and event.duration % datetime.timedelta(days=1):
        begin = d["begin"]
        raise RuntimeError(
            f"Error: event `{d.get('summary')}` begins on a date without a time, "
            "so it is an all-day event, and its duration must be in whole days. "
            "If this is *not* an all-day event, did you forget to set a start time? "
            f"For example: `begin: {begin} 10:00:00`"
        )

    if all_day:
        event.make_all_day()

    if repeat:
        interval = repeat["interval"]

        if not len(interval) == 1:
            raise RuntimeError(
                "Error: interval must specify seconds, minutes, hours, days, "
                "weeks, months, or years only"
            )

        interval_measure = list(interval.keys())[0]
        if interval_measure not in interval_type:
            raise RuntimeError(
                "Error: expected interval to be specified in seconds, minutes, "
                "hours, days, weeks, months, or years only",
            )

        freq = interval_type[interval_measure]
        count = interval[interval_measure]
        until = _until(event, repeat["until"]) if "until" in repeat else None

        # Rule that calculates the event's occurrences (in the event timezone)
        occurrences = dateutil.rrule.rrule(
            freq=freq, interval=count, until=until, dtstart=event.begin
        )

        rrule = [f"FREQ={dateutil.rrule.FREQNAMES[freq]}"]
        if count != 1:
            rrule.append(f"INTERVAL={count}")
        if until is not None:
            rrule.append(f"UNTIL={_format_dates(event, {until})[0]}")
        event.extra.append(ics.ContentLine(name="RRULE", value=";".join(rrule)))

        if "except_on" in repeat:
            add_recurrence_property(
                event,
                "EXDATE",
                _exclusion_dates(event, occurrences, repeat["except_on"]),
            )

        if "also_on" in repeat:
            add_recurrence_property(
                event, "RDATE", _addition_dates(event, repeat["also_on"])
            )

    if ics_custom:
        for line in ics_custom.split("\n"):
            if not line:
                continue
            if ":" not in line:
                raise RuntimeError(
                    f"Invalid custom ICS (expected `fieldname:value`):\n  {line}"
                )

            ruletype, content = line.split(":", maxsplit=1)
            event.extra.append(ics.ContentLine(name=ruletype, value=content))

    return event


def events_to_calendar(events: list) -> str:
    cal = ics.Calendar()
    for event in events:
        cal.events.append(event)
    return cal


def files_to_events(files: list) -> (ics.Calendar, str):
    """Process files to a list of events"""
    all_events = []
    name = None

    for f in files:
        if hasattr(f, "read"):
            calendar_yaml = yaml.load(f.read(), Loader=yaml.FullLoader)
        else:
            if not os.path.exists(f):
                raise RuntimeError(f"Cannot find included yaml file `{f}`.")
            with open(f, "rb") as fh:
                calendar_yaml = yaml.load(fh, Loader=yaml.FullLoader)
        tz = calendar_yaml.get("timezone", None)
        if tz is not None:
            tz = gettz(tz)
        if "include" in calendar_yaml:
            included_events, _name = files_to_events(
                os.path.join(os.path.dirname(f), newfile)
                for newfile in calendar_yaml["include"]
            )
            all_events.extend(included_events)
        for event in calendar_yaml.get("events", []):
            all_events.append(event_from_yaml(event, tz=tz))

        # We can only provide one calendar name, so we'll
        # keep the last one we find
        name = calendar_yaml.get("name", name)

    return all_events, name


def files_to_calendar(files: list) -> ics.Calendar:
    """'main function: list of files to our result"""
    all_events, name = files_to_events(files)

    calendar = events_to_calendar(all_events)
    if name is not None:
        calendar.extra.append(ics.ContentLine(name="NAME", value=name))
        calendar.extra.append(ics.ContentLine(name="X-WR-CALNAME", value=name))
    return calendar


# `main` is separate from `cli` to facilitate testing.
# The only difference being that `main` raises errors while
# `cli` prints them and exits with errorcode 1
def main(argv: list):
    if len(argv) < 2:
        raise RuntimeError("Usage: yaml2ics.py FILE1.yaml FILE2.yaml ...")

    files = argv[1:]
    for f in files:
        if not os.path.isfile(f):
            raise RuntimeError(f"Error: {f} is not a file")

    calendar = files_to_calendar(files)

    # The serializer already uses CRLF. Windows text output would add a second CR.
    content = calendar.serialize() + "\r\n"
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(content.encode("utf-8"))
    else:  # Text-only streams such as io.StringIO
        sys.stdout.write(content)


def cli():
    try:
        main(sys.argv)
    except Exception as e:
        print(e, file=sys.stderr)
        sys.exit(-1)


if __name__ == "__main__":  # pragma: no cover
    cli()
