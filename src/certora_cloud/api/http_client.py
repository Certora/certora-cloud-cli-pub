# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""Client module for Certora Cloud."""

from collections.abc import Callable
from functools import lru_cache
from typing import Any, Literal, overload

import niquests
from aiolimiter import AsyncLimiter
from niquests.cookies import RequestsCookieJar

from certora_cloud.exceptions import CertoraCredentialsError
from certora_cloud.utils import copy_type
from certora_login import get_credentials

# Plugins may register callables that further configure a freshly created
# session — for example to install an alternative request-signing scheme. A
# configurator receives the session and whether cookie credentials were found,
# and returns
# ``True`` if it supplied an alternative auth mechanism (so that the absence of
# local credentials is not treated as an error).
SessionConfigurator = Callable[["niquests.Session | AsyncSession", bool], bool]
SESSION_CONFIGURATORS: list[SessionConfigurator] = []


class AsyncSession(niquests.AsyncSession):
    """Asynchronous niquests session for Certora Cloud."""

    @copy_type(niquests.AsyncSession.__init__)
    def __init__(self, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401
        """Initialize the asynchronous session."""
        super().__init__(*args, **kwargs)

        self.__limiter = AsyncLimiter(10, 1)  # 10 requests per second

    @copy_type(niquests.AsyncSession.request)
    async def request(self, *args: Any, **kwargs: Any) -> Any:  # type: ignore[override] # noqa: ANN401
        """Make an HTTP request."""
        async with self.__limiter:
            return await super().request(*args, **kwargs)


@overload
def get_session(*, use_async: Literal[False] = False) -> niquests.Session: ...


@overload
def get_session(*, use_async: Literal[True]) -> AsyncSession: ...


@lru_cache
def get_session(*, use_async: bool = False) -> niquests.Session | AsyncSession:
    """Get niquests session with Certora cookies."""
    session = AsyncSession() if use_async else niquests.Session()

    credentials = get_credentials()
    authed = False

    if credentials:
        cookies = session.cookies

        # By default it should be RequestsCookieJar but as it can also accept a
        # ``cookielib.CookieJar`` compatible object we need it for typing check.
        if isinstance(cookies, RequestsCookieJar):
            for name, value in credentials.items():
                cookies.set(name, str(value), domain="certora.com")

        authed = True

    # Let plugins configure the session (e.g. an alternative signing scheme). A
    # configurator returning True supplies its own auth mechanism.
    for configure in SESSION_CONFIGURATORS:
        if configure(session, bool(credentials)):
            authed = True

    if not authed:
        msg = "No credentials found. Please login first."
        raise CertoraCredentialsError(msg)

    return session


def register_session_configurator(configurator: SessionConfigurator) -> None:
    """Register a session configurator (used by plugins).

    Clears the ``get_session`` cache so the configurator takes effect even if a
    session was already created.
    """
    SESSION_CONFIGURATORS.append(configurator)
    get_session.cache_clear()  # type: ignore[attr-defined]  # pyright: ignore[reportFunctionMemberAccess]


def get_async_session() -> AsyncSession:
    """Get asynchronous niquests session with Certora cookies."""
    # mypy had issue with get_sync_session = partial(get_session, use_async=False)
    return get_session(use_async=True)
