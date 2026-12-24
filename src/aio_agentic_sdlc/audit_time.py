"""The time an approval, decision or evidence record is stamped with.

Agents have no reliable clock, and one that had to supply a time invented it.
So the time defaults to now, and a time in the future is refused. A past time
stays allowed, because a person may decide before the decision is recorded.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

# Clocks on two machines may differ a little.
CLOCK_SKEW = timedelta(minutes=2)


class AuditTimeError(ValueError):
    """The given time can't be when the recorded event happened."""


def audit_time(value: str | None, name: str) -> datetime:
    """Parse one ISO-8601 time, or return the current time when none is given."""

    now = datetime.now(timezone.utc)
    if value is None:
        return now
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise AuditTimeError(f"{name} must be an ISO-8601 timestamp") from error
    if parsed.utcoffset() is None:
        raise AuditTimeError(f"{name} must be timezone-aware")
    if parsed > now + CLOCK_SKEW:
        raise AuditTimeError(
            f"{name} is in the future: it is now {now.isoformat(timespec='seconds')}. "
            f"Leave {name} out to use the current time."
        )
    return parsed
