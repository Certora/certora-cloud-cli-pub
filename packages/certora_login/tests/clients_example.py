# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""Example of making requests to the server using various clients."""

import asyncio
import pprint as pp
from typing import Literal

import aiohttp
import httpx
import requests

from certora_login import SERVERS, CertoraTokens, login

SERVER: Literal["dev"] = "dev"


def requests_request(credentials: CertoraTokens) -> None:
    """Make a request to the server using requests."""
    session = requests.Session()

    for name, value in credentials.items():
        session.cookies.set(name, str(value), domain="certora.com")

    res = session.get(f"{SERVERS[SERVER]}/who-am-i")

    print("Hello from requests!")  # noqa: T201
    pp.pp(res.json())


def httpx_request(credentials: CertoraTokens) -> None:
    """Make a request to the server using httpx."""
    with httpx.Client(
        base_url=SERVERS[SERVER],
        cookies={name: str(value) for name, value in credentials.items()},
    ) as client:
        res = client.get("/who-am-i")

        print("Hello from httpx!")  # noqa: T201
        pp.pp(res.json())


async def async_httpx_request(credentials: CertoraTokens) -> None:
    """Make an async request to the server using httpx."""
    async with httpx.AsyncClient(
        base_url=SERVERS[SERVER],
        cookies={name: str(value) for name, value in credentials.items()},
    ) as client:
        res = await client.get("/who-am-i")
        print("Hello from async httpx!")  # noqa: T201
        pp.pp(res.json())


async def aiohttp_request(credentials: CertoraTokens) -> None:
    """Make an async request to the server using aiohttp."""
    async with aiohttp.ClientSession(
        base_url=SERVERS[SERVER],
        cookies={name: str(value) for name, value in credentials.items()},
    ) as client:
        res = await client.get("/who-am-i")
        print("Hello from aiohttp!")  # noqa: T201
        pp.pp(res.json())


def main() -> None:
    """Make requests to the server using various clients."""
    credentials = login(env=SERVER)
    httpx_request(credentials)
    asyncio.run(async_httpx_request(credentials))
    asyncio.run(aiohttp_request(credentials))


if __name__ == "__main__":
    main()
