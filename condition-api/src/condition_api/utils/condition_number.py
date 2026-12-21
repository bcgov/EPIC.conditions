# Copyright © 2026 Province of British Columbia
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Condition number rules.

A condition number is the identifier a source document gives a condition: a
whole number such as ``7`` or an alphanumeric one such as ``A7`` or ``7A``. It
is stored exactly as written, but two numbers that differ only in letter case
(``A7`` and ``a7``) are the same number for duplicate checks and amendments.
"""
import re

from sqlalchemy import func

CONDITION_NUMBER_MAX_LENGTH = 50
CONDITION_NUMBER_ERROR = "Use only letters and numbers, for example 7 or A7."

_VALID = re.compile(r"[A-Za-z0-9]+")
_TOKENS = re.compile(r"\d+|[A-Za-z]+")


def normalize_condition_number(value):
    """Return the condition number to store, or None when blank.

    Surrounding spaces are removed. Raises ValueError with the user-facing
    message when the value is anything but letters and digits.
    """
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError(CONDITION_NUMBER_ERROR)
    text = str(value).strip()
    if not text:
        return None
    if not _VALID.fullmatch(text) or not text.isascii():
        raise ValueError(CONDITION_NUMBER_ERROR)
    if len(text) > CONDITION_NUMBER_MAX_LENGTH:
        raise ValueError(f"Condition Number must be {CONDITION_NUMBER_MAX_LENGTH} characters or fewer.")
    return text


def condition_number_key(value):
    """Case-insensitive comparison key: A7 and a7 compare equal, 7 and A7 do not."""
    if value is None:
        return None
    return str(value).strip().upper()


def condition_number_column_key(column):
    """SQL expression matching condition_number_key, for joins and filters."""
    return func.upper(column)


def condition_number_sort_key(value):
    """Natural sort key: 1, 2, 7, 7A, 10, A1, A2, A10, B1, then blanks."""
    key = condition_number_key(value)
    if not key:
        return (1, (), "")
    tokens = tuple(
        (0, int(token), "") if token.isdigit() else (1, 0, token)
        for token in _TOKENS.findall(key)
    )
    return (0, tokens, key)
