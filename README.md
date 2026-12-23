[![PyPI](https://img.shields.io/pypi/v/yaml2ics)](https://pypi.org/project/yaml2ics/)
[![Test status](https://github.com/scientific-python/yaml2ics/workflows/test/badge.svg?branch=main)](https://github.com/scientific-python/yaml2ics/actions?query=workflow%3A%22test%22)
[![Test coverage](https://codecov.io/gh/scientific-python/yaml2ics/branch/main/graph/badge.svg)](https://app.codecov.io/gh/scientific-python/yaml2ics/branch/main)

# YAML to iCalendar (ics)

| WARNING: this project is still in beta. Beware of breaking changes! |
| ------------------------------------------------------------------- |

Convert YAML files to .ics files which can be imported into other
calendar applications.

Features include:

- Converting single .yaml files, or combining multiple into one .ics
  file.
- ics fields: name, summary, description, location, timezone, repeat
- Specify event start+end or start+duration
- Recurring events (basic support)
- All-day events, also over multiple days
- Timezone specification (default or per-event)

## Installation

```
pip install yaml2ics
```

## Usage

To produce a calendar from a list of events:

```
python yaml2ics.py example/test_calendar.yaml
```

To combine lists of events in to a calendar:

```
python yaml2ics.py example/test_calendar.yaml example/another_calendar.yaml
```

## Syntax

Please see `example/test_calendar.yaml` for a full demo including
explanations. Below is a minimal template that shows the basic idea:

```yaml
name: Calendar Name
timezone: Europe/Helsinki # default timezone for events, optional

events:
  - summary: The event title
    begin: 2021-09-21 15:00:00
    duration:
      minutes: 30
    location: |
      https://meet.jit.si/example
    description: |
      In this meeting we will ...
```

### All-day events

An event is all-day if `begin` is a date without a time:

```yaml
- summary: Earth Day
  begin: 2025-04-22

- summary: Conference
  begin: 2025-07-07
  end: 2025-07-11 # last day of the event, included
```

For a multi-day event, give the last day as `end`, or give a
`duration` in days. All-day events have no timezone.

### Recurring events

```yaml
- summary: Team meeting
  begin: 2022-07-01 10:00:00
  duration:
    minutes: 60
  repeat:
    interval:
      weeks: 1 # seconds, minutes, hours, days, weeks, months, or years
    until: 2022-12-31 # optional
    except_on:
      - 2022-07-15 # all occurrences on that day
      - 2022-07-22 10:00:00 # only the occurrence at that time
    also_on:
      - 2022-07-16 # at the event start time
      - 2022-07-23 14:00:00
```

- `until` is optional; without it, the event repeats without end.
  `until` is inclusive. A date includes all occurrences that start on
  or before that day. A date and time includes all occurrences that
  start at or before that time.
- `except_on` removes occurrences. A date removes all occurrences on
  that day. A date and time removes the occurrence that starts at that
  time. Each entry must match an occurrence; if not, `yaml2ics` stops
  with an error.
- `also_on` adds occurrences. A date adds an occurrence at the event
  start time on that day. A date and time adds an occurrence at that
  time.
- Dates and times are read in the event timezone, unless they include
  an offset. A day is a day in the event timezone. Viewers in other
  timezones see the same occurrences removed or added.

Lines under an `ics` field are copied to the event as written. For an
all-day event, a custom `RRULE` must use a date for `UNTIL`
(`UNTIL=20280422`, not `UNTIL=20280422T000000`).

### Timezones

The event timezone can be specified in three ways (in reverse order of precedence):

1. Using the `timezone: ...` field, as shown above under "Syntax".
2. Adding it to an individual event:

   ```yaml
   - summary: My event
     timezone: America/Los_Angeles
   ```

3. By specifying a timezone in the event start time:

   ```
   2021-09-21 15:00:00 +07:00
   ```

Valid timezones are listed at https://datetime.app/iana-timezones

If no timezone is set, we default to UTC. And, in fact, this is the
recommended way to use UTC. Timezones like `Etc/UTC` are not well
understood by, e.g., Google Calendar.

## Contributing

Contributions are welcomed!

To install the development version, fork the source of the project and make an
editable install:

```
pip install -e ".[test]"
```

To test:

```
pytest
```

Generate a coverage report with:

```
pytest --cov-report term-missing --cov yaml2ics
```

[ruff](https://docs.astral.sh/ruff/) and other linters are used to auto-format
files (and enforced by CI). To install the git hooks, use `pre-commit install`.
To run the auto-formatting manually, use `pre-commit run --all-files`.
