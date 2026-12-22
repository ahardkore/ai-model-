"""Reminders use naive device-local wall time, not portable UTC instants.

Offset-bearing inputs are rejected rather than silently changing their meaning.
"""
from datetime import datetime


def normalize(value):
    if not isinstance(value, str):
        raise ValueError('Reminder time must be device-local text')
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError('Enter a valid device-local reminder time') from error
    if parsed.tzinfo is not None:
        raise ValueError('Use device-local time without a UTC offset; check the Grove host timezone')
    return parsed.strftime('%Y-%m-%d %H:%M')
