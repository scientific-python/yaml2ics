import datetime
import io
import os
import sys
import zoneinfo

import pytest

from yaml2ics import event_from_yaml, files_to_events, main

basedir = os.path.abspath(os.path.join(os.path.dirname(__file__)))
example_calendar = os.path.join(basedir, "../example/test_calendar.yaml")


def test_cli():
    main(["yaml2ics.py", example_calendar])

    with pytest.raises(RuntimeError) as e:
        main(["yaml2ics.py"])
        assert "Usage:" in str(e)

    with pytest.raises(RuntimeError) as e:
        main(["yaml2ics.py", "syzygy.yaml"])
        assert "is not a file" in str(e)


def test_cli_preserves_crlf_on_windows(monkeypatch, tmp_path):
    source = tmp_path / "meeting.yaml"
    source.write_text(
        "events:\n"
        "  - summary: Café\n"
        "    begin: 2026-03-25 09:00:00\n"
        "    duration: {minutes: 30}\n",
        encoding="utf-8",
    )
    # Exercise Windows newline translation on every platform.
    output = io.BytesIO()
    stdout = io.TextIOWrapper(output, encoding="utf-8", newline="\r\n")
    monkeypatch.setattr(sys, "stdout", stdout)
    main(["yaml2ics.py", str(source)])
    stdout.flush()

    data = output.getvalue()
    assert data.startswith(b"BEGIN:VCALENDAR\r\n")
    assert data.endswith(b"END:VCALENDAR\r\n")
    assert b"\r\n".join(data.splitlines()) + b"\r\n" == data
    assert "SUMMARY:Café".encode() in data


def test_errors():
    begin = datetime.date(2025, 12, 1)
    with pytest.raises(RuntimeError) as e:
        event_from_yaml({"begin": begin, "repeat": {"interval": {}}})
    assert "interval must specify" in str(e)

    with pytest.raises(RuntimeError) as e:
        event_from_yaml({"begin": begin, "ics": "123"})
    assert "Invalid custom ICS" in str(e)

    with pytest.raises(RuntimeError) as e:
        event_from_yaml({"begin": begin, "repeat": {"interval": {"epochs": 4}}})
    assert "expected interval to be specified in seconds, minutes" in str(e)


def test_invalid_timezone():
    f = io.BytesIO(b"""
    name: Invalid tz cal
    timezone: US/Pacificana
     """)
    with pytest.raises(zoneinfo.ZoneInfoNotFoundError):
        files_to_events([f])
