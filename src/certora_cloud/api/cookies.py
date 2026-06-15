# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""Utilities for interaction with cookies."""

from niquests.cookies import RequestsCookieJar

from .http_client import get_session


def cookies_file() -> str:
    """Create a string representation of cookies for certora.com domain.

    This file is compatible with curl and wget:
        - https://scrapingant.com/blog/wget-cookies
        - https://curl.se/docs/http-cookies.html
    """
    session = get_session()

    res = []

    if isinstance(session.cookies, RequestsCookieJar):
        for cookie in session.cookies:
            if not cookie.domain.endswith("certora.com"):
                continue
            res.append(
                [
                    cookie.domain,
                    str(cookie.domain_specified).upper(),
                    cookie.path,
                    str(cookie.secure).upper(),
                    cookie.expires or 0,
                    cookie.name,
                    cookie.value,
                ]
            )

    return "\n".join(
        (
            "# Netscape HTTP Cookie File",
            *("\t".join((str(x) or "") for x in c) for c in res),
        )
    )


def cookies_env(*, export: bool = True) -> str:
    """Create a string representation of cookies as environment variables."""
    session = get_session()

    res = []

    if isinstance(session.cookies, RequestsCookieJar):
        for cookie in session.cookies:
            if not cookie.domain.endswith("certora.com"):
                continue
            cstr = f"CERTORA_COOKIE_{cookie.name}={cookie.value}"
            if export:
                cstr = f"export {cstr}"
            res.append(cstr)

    return "\n".join(res)
