"""Today's date for the system prompts of the orchestrator and the agents.

Models take the year of their training data for the present: every web search of the
Reiseplaner run (2026-11-30) asked for April 2025. The runtime sets the date of this
computer when a prompt is built, so a network used on another day gets that day. Only the
date: a time would change the prompt on every call and spoil the model's prompt cache. The
datetime tool still gives the time, time zones and date arithmetic.
"""

from __future__ import annotations

from datetime import date, datetime

_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def today_section(day: date | None = None) -> str:
    """'# Today' with the local date in words and as ISO date (no locale: names stay English)."""
    day = day or datetime.now().astimezone().date()
    words = f"{_WEEKDAYS[day.weekday()]}, {day.day} {_MONTHS[day.month - 1]} {day.year}"
    return (
        "# Today\n"
        f"Today is {words} ({day.isoformat()}), the local date of this computer. "
        "Use it for anything that depends on the date, such as the next April or how old a source is; "
        "your training data is older."
    )
