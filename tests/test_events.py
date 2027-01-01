import io

import pytest

from yaml2ics import event_from_yaml, files_to_events

from .util import parse_yaml


def extra_lines(event, name):
    return [
        line.serialize().replace("\r\n ", "")
        for line in event.extra
        if line.name == name
    ]


def test_reused_yaml_event_keeps_repeat_and_end():
    source = io.StringIO(
        "events:\n"
        "  - &session\n"
        "    summary: Workshop\n"
        "    begin: 2025-06-02\n"
        "    end: 2025-06-03\n"
        "    repeat: {interval: {weeks: 1}}\n"
        "  - *session\n"
    )
    first, second = files_to_events([source])[0]
    assert extra_lines(second, "RRULE") == extra_lines(first, "RRULE")
    assert second.end == first.end


def test_basic_structure():
    event = event_from_yaml(
        parse_yaml(
            """
            summary: Earth Day
            begin: 2021-04-22
            location: https://earthday.org
            """
        )
    )

    # All lines must be separated by CRLF
    event_str = event.serialize()
    lines = event_str.split("\n")
    for line in lines[:-1]:
        assert line.endswith("\r")
    assert "SUMMARY:Earth Day" in event_str
    assert "LOCATION:https://earthday.org" in event_str
    # All events must have a DTSTAMP
    assert "DTSTAMP" in event_str


def test_all_day_event():
    event = event_from_yaml(
        parse_yaml(
            """
            summary: Earth Day
            begin: 2021-04-22
            location: https://earthday.org
            """
        )
    )
    event_str = event.serialize()
    assert event_str.startswith("BEGIN:VEVENT")
    assert event_str.endswith("END:VEVENT")
    assert "DTSTART;VALUE=DATE:20210422" in event_str
    # ics 0.8.0 does have DTEND that is the next day.
    # assert 'DTEND' not in event_str


@pytest.mark.parametrize(
    ("length", "expected"),
    [
        ("end: 2025-01-02", "DTEND;VALUE=DATE:20250103"),
        ("duration: {days: 2}", "DURATION:P2D"),
    ],
)
def test_multi_day_all_day_event(length, expected):
    """An event with dates for `begin` and `end` or a duration spans whole days."""
    event = event_from_yaml(
        parse_yaml(
            f"""
            summary: New Year holidays
            timezone: America/Los_Angeles
            begin: 2025-01-01
            {length}
            """
        )
    )
    event_str = event.serialize()
    assert "DTSTART;VALUE=DATE:20250101" in event_str
    # `end` is the last day (2 January); DTEND is exclusive (3 January)
    assert expected in event_str


def test_all_day_event_with_end_on_begin():
    """An all-day event that ends on its begin date spans one day."""
    event = event_from_yaml(
        parse_yaml(
            """
            summary: New Year
            begin: 2025-01-01
            end: 2025-01-01
            """
        )
    )
    assert "DTEND;VALUE=DATE:20250102" in event.serialize()


def test_all_day_event_with_time_end():
    """An all-day event with a date and time as `end` raises an error."""
    with pytest.raises(RuntimeError, match="must have a date as end"):
        event_from_yaml(
            parse_yaml(
                """
                summary: New Year
                begin: 2025-01-01
                end: 2025-01-02 12:00:00
                """
            )
        )


@pytest.mark.parametrize("duration", ["{minutes: 60}", "{days: 1, hours: 2}"])
def test_all_day_event_with_partial_day_duration(duration):
    """An all-day event with a duration that is not whole days raises an error."""
    with pytest.raises(RuntimeError, match="duration must be in whole days"):
        event_from_yaml(
            parse_yaml(
                f"""
                summary: Weekly meeting
                begin: 2026-01-13
                duration: {duration}
                """
            )
        )


def test_rrule():
    """All-day events end the repeat with a DATE, which includes that day."""
    event = event_from_yaml(
        parse_yaml(
            """
            summary: Earth Day
            begin: 2021-04-22
            repeat:
              interval:
                years: 1
              until: 2030-04-22
            """
        )
    )
    assert extra_lines(event, "RRULE") == ["RRULE:FREQ=YEARLY;UNTIL=20300422"]


def test_until_date_includes_last_day():
    """A date in `until` includes all occurrences on that day."""
    event = event_from_yaml(
        parse_yaml(
            """
            summary: Weekly
            timezone: Europe/Paris
            begin: 2023-03-10 09:00:00
            duration: {minutes: 60}
            repeat:
              interval:
                weeks: 1
              until: 2023-05-05
              except_on:
                - 2023-05-05
            """
        )
    )
    # 23:59:59 Paris time is 21:59:59 UTC in May (UTC+2)
    assert extra_lines(event, "RRULE") == ["RRULE:FREQ=WEEKLY;UNTIL=20230505T215959Z"]
    # The occurrence on the last day exists, so it can be excluded
    assert extra_lines(event, "EXDATE") == ["EXDATE:20230505T070000Z"]


def test_repeat_without_until():
    """Without `until`, the event repeats without end, and `except_on` still works."""
    event = event_from_yaml(
        parse_yaml(
            """
            summary: Weekly
            timezone: Europe/Paris
            begin: 2023-03-10 09:00:00
            duration: {minutes: 60}
            repeat:
              interval:
                weeks: 1
              except_on:
                - 2050-03-11
            """
        )
    )
    assert extra_lines(event, "RRULE") == ["RRULE:FREQ=WEEKLY"]
    # 09:00 Paris time is 08:00 UTC in March (UTC+1)
    assert extra_lines(event, "EXDATE") == ["EXDATE:20500311T080000Z"]


@pytest.mark.parametrize(
    "until",
    [
        "2023-05-05 09:00:00",  # read in the event timezone
        "2023-05-05 09:00:00 +02:00",  # explicit offset
    ],
)
def test_until_datetime(until):
    """A datetime in `until` is used as given, and includes an occurrence at it."""
    yaml = f"""
        summary: Weekly
        timezone: Europe/Paris
        begin: 2023-03-10 09:00:00
        duration: {{minutes: 60}}
        repeat:
          interval:
            weeks: 1
          until: {until}
          except_on:
            - {until}
        """
    event = event_from_yaml(parse_yaml(yaml))
    # 09:00 Paris time is 07:00 UTC in May (UTC+2)
    assert extra_lines(event, "RRULE") == ["RRULE:FREQ=WEEKLY;UNTIL=20230505T070000Z"]
    # The occurrence at `until` exists, so it can be excluded
    assert extra_lines(event, "EXDATE") == ["EXDATE:20230505T070000Z"]


def test_exception():
    """Dates and datetimes without an offset are read in the event timezone."""
    event = event_from_yaml(
        parse_yaml(
            """
            summary: Recurring event with exception and additional date
            timezone: America/Los_Angeles
            begin: 2022-07-01 10:00:00
            duration: {minutes: 60}
            repeat:
              interval:
                hours: 4
              until: 2022-07-31
              except_on:
                - 2022-07-13
                - 2022-07-14 06:00:00
              also_on:
                - 2022-12-24 06:00:00
            """
        )
    )
    # 2022-07-13 removes all six occurrences on that day (Los Angeles time);
    # 2022-07-14 06:00:00 removes only the 06:00 Los Angeles occurrence
    assert extra_lines(event, "EXDATE") == [
        "EXDATE:20220713T090000Z,20220713T130000Z,20220713T170000Z,"
        "20220713T210000Z,20220714T010000Z,20220714T050000Z,20220714T130000Z"
    ]
    # 06:00 Pacific Standard Time is 14:00 UTC
    assert extra_lines(event, "RDATE") == ["RDATE:20221224T140000Z"]


def test_exception_dates_in_utc():
    """Dates on a UTC event resolve to the event start time."""
    event = event_from_yaml(
        parse_yaml(
            """
            summary: Biweekly call
            begin: 2022-09-20 23:00:00 +00:00
            end: 2022-09-21 00:00:00 +00:00
            repeat:
              interval:
                days: 14
              until: 2025-01-01 00:00:00 +00:00
              except_on:
                - 2023-05-30
              also_on:
                - 2023-05-31
            """
        )
    )
    # Dates resolve to the event's start time on that day
    assert extra_lines(event, "EXDATE") == ["EXDATE:20230530T230000Z"]
    assert extra_lines(event, "RDATE") == ["RDATE:20230531T230000Z"]


def test_all_day_exception():
    """All-day events emit except_on/also_on dates with VALUE=DATE.

    All-day events fall on the same date everywhere in the world, so
    no need to worry about timezones.
    """
    event = event_from_yaml(
        parse_yaml(
            """
            summary: Earth Day
            timezone: Asia/Tokyo
            begin: 2021-04-22
            repeat:
              interval:
                years: 1
              until: 2030-04-22
              except_on:
                - 2025-04-22
              also_on:
                - 2025-04-23
            """
        )
    )
    assert extra_lines(event, "EXDATE") == ["EXDATE;VALUE=DATE:20250422"]
    assert extra_lines(event, "RDATE") == ["RDATE;VALUE=DATE:20250423"]


def test_exception_day_boundaries():
    """A date excludes occurrences from 00:00 on that day up to 00:00 on the next day.

    The occurrence at 00:00 on the date is excluded; the one at 00:00 on the
    next day is kept.
    """
    event = event_from_yaml(
        parse_yaml(
            """
            summary: Twice daily
            timezone: America/Los_Angeles
            begin: 2022-07-01 00:00:00
            duration: {minutes: 60}
            repeat:
              interval:
                hours: 12
              until: 2022-07-31
              except_on:
                - 2022-07-13
            """
        )
    )
    # Los Angeles is at UTC-7 in July:
    # 00:00 and 12:00 on 13 July are 07:00 and 19:00 UTC, and are excluded;
    # 00:00 on 14 July is 07:00 UTC on 14 July, and is kept
    assert extra_lines(event, "EXDATE") == ["EXDATE:20220713T070000Z,20220713T190000Z"]


def test_exception_with_explicit_offset():
    """An offset in `except_on`, as in `begin`, selects that exact moment."""
    event = event_from_yaml(
        parse_yaml(
            """
            summary: Biweekly call
            begin: 2022-09-20 23:00:00 +00:00
            end: 2022-09-21 00:00:00 +00:00
            repeat:
              interval:
                days: 14
              until: 2025-01-01 00:00:00 +00:00
              except_on:
                - 2023-05-30 23:00:00 +00:00
            """
        )
    )
    assert extra_lines(event, "EXDATE") == ["EXDATE:20230530T230000Z"]


def test_exception_across_dst():
    """Exclusions use the UTC offset of their own date, not of `begin`."""
    event = event_from_yaml(
        parse_yaml(
            """
            summary: Weekly
            timezone: America/Los_Angeles
            begin: 2022-07-01 10:00:00
            duration: {minutes: 60}
            repeat:
              interval:
                weeks: 1
              until: 2022-12-31
              except_on:
                - 2022-07-08 10:00:00
                - 2022-12-02 10:00:00
                - 2022-12-09
            """
        )
    )
    # 10:00 Los Angeles is 17:00 UTC in summer (UTC-7) and 18:00 UTC in winter (UTC-8)
    assert extra_lines(event, "EXDATE") == [
        "EXDATE:20220708T170000Z,20221202T180000Z,20221209T180000Z"
    ]


@pytest.mark.parametrize(
    "except_on",
    [
        "2022-07-12",  # no occurrence on that day
        "2022-07-05 11:00:00",  # wrong time
        "2022-12-02 10:00:00 -07:00",  # summer offset in winter
    ],
)
def test_exception_without_occurrence(except_on):
    """An `except_on` entry that matches no occurrence raises an error."""
    yaml = f"""
        summary: Weekly
        timezone: America/Los_Angeles
        begin: 2022-07-01 10:00:00
        duration: {{minutes: 60}}
        repeat:
          interval:
            weeks: 1
          until: 2022-12-31
          except_on:
            - {except_on}
        """
    with pytest.raises(RuntimeError, match="does not match any occurrence"):
        event_from_yaml(parse_yaml(yaml))


def test_all_day_exception_without_occurrence():
    """An all-day `except_on` date that matches no occurrence raises an error."""
    yaml = """
        summary: Earth Day
        begin: 2021-04-22
        repeat:
          interval:
            years: 1
          until: 2030-04-22
          except_on:
            - 2025-04-23
        """
    with pytest.raises(RuntimeError, match="does not match any occurrence"):
        event_from_yaml(parse_yaml(yaml))


def test_event_with_time_range():
    event = event_from_yaml(
        parse_yaml(
            """
            summary: Event of the Century
            begin: 2021-09-21 15:00:00 -07:00
            end: 2021-09-21 15:30:00 -07:00
            description: |
              Meet the team on the northern side of the field.
            """
        )
    )
    event_str = event.serialize()
    assert "DTSTART" in event_str
    assert "DTEND" in event_str


def test_event_with_duration():
    event = event_from_yaml(
        parse_yaml(
            """
            summary: Event of the Century
            begin: 2021-09-21 15:00:00 -07:00
            duration:
              minutes: 30
            description: |
              Meet the team on the northern side of the field.
            """
        )
    )
    event_str = event.serialize()
    assert "DURATION:PT30M" in event_str
    assert "DTEND" not in event_str
    assert "DTSTART" in event_str


def test_event_with_custom_ics():
    event = event_from_yaml(
        parse_yaml(
            """
            summary: Earth Day
            begin: 2021-04-22
            ics: |
              RRULE:FREQ=YEARLY;UNTIL=20280422
            """
        )
    )
    event_str = event.serialize()
    assert "RRULE:FREQ=YEARLY;UNTIL=20280422" in event_str


def test_events_with_multiple_timezones():
    f = io.BytesIO(b"""
        name: Multiple Timezone Cal
        timezone: America/Los_Angeles
        events:
          - summary: Meeting A
            begin: 2025-07-15 17:00:00 +00:00
            duration: { minutes: 60 }
          - summary: Meeting B
            timezone: UTC
            begin: 2025-12-01 09:00:00
            duration: { minutes: 60 }
          - summary: Meeting C
            begin: 2025-09-02 17:00:00
            duration: { minutes: 60 }
          - summary: Meeting D
            begin: 2025-12-01 09:00:00
            duration: { minutes: 60 }
    """)
    events, _ = files_to_events([f])
    assert events[0].begin.tzname() in ("UTC", "Coordinated Universal Time")
    assert events[1].begin.tzname() in ("UTC", "Coordinated Universal Time")
    assert events[2].begin.tzname() == "PDT"
    assert events[3].begin.tzname() == "PST"


def test_events_without_timezone():
    f = io.BytesIO(b"""
        name: Default Timezone
        events:
          - summary: Meeting A
            begin: 2025-09-02 17:00:00
            duration: { minutes: 60 }
          - summary: Meeting B
            begin: 2025-12-01 09:00:00
            end: 2025-12-01 10:00:00
    """)
    events, _ = files_to_events([f])
    assert events[0].begin.tzname() in ("UTC", "Coordinated Universal Time")
    assert events[1].begin.tzname() in ("UTC", "Coordinated Universal Time")
