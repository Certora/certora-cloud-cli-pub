# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""Data models for the certora-login package."""

from typing import Literal, TypedDict

Env = Literal["prod", "stg", "dev"]


class _NotSetT:
    """Sentinel type for unset kwargs (check via ``isinstance(x, _NotSetT)``)."""


_NotSet = _NotSetT()


class CertoraTokens(TypedDict):
    """CertoraTokens represents the tokens returned by the Certora login API."""

    certoraToken: str
    certoraRefreshToken: str
    user: str
    timestamp: int


def cookie_string(credentials: CertoraTokens) -> str:
    """Convert credentials to a cookie string.

    This function converts the credentials to a cookie string that can be used
    in an HTTP request. The timestamp field is excluded from the cookie string.

    Args:
        credentials (CertoraTokens): Credentials to convert

    """
    return "; ".join(f"{k}={v}" for k, v in credentials.items() if k != "timestamp")
