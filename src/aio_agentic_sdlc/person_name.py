"""The name a decision or record is stored under.

These names go into files that Git tracks and that may become public. An agent that
was given no name used the account's email address. So an email address is refused.
"""

from __future__ import annotations

import argparse
import re

# A version after an @, such as in `some-agent@2.1.0`, is no address.
_EMAIL = re.compile(r"[^\s@<>]+@(?:[\w-]+\.)+[A-Za-z]{2,}\b")


class PersonNameError(argparse.ArgumentTypeError, ValueError):
    """The value would put an email address into a tracked file."""


def person_name(value: str) -> str:
    """Return the name, or refuse it when it holds an email address."""

    if _EMAIL.search(value):
        raise PersonNameError(
            "that is an email address, and it would be stored in the project's files. "
            "Ask the person which name to record"
        )
    return value


def person_option(_context, _parameter, value: str | None) -> str | None:
    """Check a click option that takes a name."""

    import click

    try:
        return None if value is None else person_name(value)
    except PersonNameError as error:
        raise click.BadParameter(str(error)) from error
