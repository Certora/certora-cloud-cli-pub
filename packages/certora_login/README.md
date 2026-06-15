# Certora Python CLI Login

This package provides a way to login to the Certora platform and get the credentials. It
can be used as both a library and a CLI tool. For credentials storage, it uses the
[keyring] library by default, but it can also store credentials in a file.

## Installation

The package is not published on PyPI. You can install it directly from the GitHub
repository:

```shell
# HTTPS + Git
pip install "certora-login[keyring] @ git+https://github.com/Certora/certora-cloud-cli-pub.git#egg=certora-login&subdirectory=packages/certora_login"
pip install "git+https://github.com/Certora/certora-cloud-cli-pub.git#egg=certora-login&subdirectory=packages/certora_login"
# SSH + Git
pip install "certora-login[keyring] @ git+ssh://git@github.com/Certora/certora-cloud-cli-pub.git#egg=certora-login&subdirectory=packages/certora_login"
pip install "git+ssh://git@github.com/Certora/certora-cloud-cli-pub.git#egg=certora-login&subdirectory=packages/certora_login"
```

## Usage

This packages several functions but the main ones are `login`, `get_credentials`,
and `delete_credentials`.

```python
from certora_login import login


def login(
    env: Literal['dev', 'stg', 'prod'] = 'prod',
    *,
    force_file: bool = False,
    save: bool = True,
    no_browser: bool = False,
) -> certora_login.models.CertoraTokens
"""Login to Certora.

This function will try to get the credentials from the keyring and refresh the token
if possible. If the token is invalid or not available, it will start the PKCE login
flow.

Args:
    env (Literal["dev", "stg", "prod"], optional): Environment. Defaults to "prod".
    force_file (bool, optional): Force saving to file even if keyring is available.
        Defaults to False.
    save (bool, optional): Save the credentials. Defaults to True.
    no_browser (bool, optional): Do not open the browser. Defaults to False.

Returns:
    CertoraTokens: Certora tokens
"""
```

`CertoraTokens` is a dictionary (`TypedDict`) with the following structure:

```json
{
    "certoraToken": str,
    "certoraRefreshToken": str,
    "user": str,
    "timestamp": int
}
```

Function `delete_credentials` from both keyring and file:

```python
from certora_login import delete_credentials


delete_credentials()
```

### Examples With Common Python Clients

The following is an example of making requests to the server using various clients:

```python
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
```

## CLI Login

This is an example of a CLI login flow using the `certora-login` package. The CLI
is only intended to be used for test purposes, for most use cases you should use the
higher level `certora-cloud` CLI which provides more functionality.

```console
$  certora-login --help
usage: certora-login [-h] [-e {prod,stg,dev}] [--force-file] [--no-save] [-q] [-f] [--no-browser]

Login to Certora CLI and save credentials

options:
  -h, --help            show this help message and exit
  -e {prod,stg,dev}, --env {prod,stg,dev}
                        Environment to login to (prod, stg, dev)
  --force-file          Save credentials to file even if keyring is available
  --no-save             Do not save credentials
  -q, --quiet           Do not print output
  -f, --force-refresh   Delete and refresh credentials
  --no-browser          Do not open the browser for login. Also available as `BROWSER=true` certora-login
```

Login to the `dev` environment:

```console
$ certora-login -e dev
2024-08-16 16:48:53,024 - certora_login.credentials - INFO - Reading credentials from keyring
2024-08-16 16:48:53,027 - certora_login.login_flow - INFO - Callback url: https://vaas-dev.certora.com/login?redirect_uri=http://localhost:51352/client/callback/login&...
127.0.0.1 - - [16/Aug/2024 16:49:04] "GET /client/callback/login?code=123456 HTTP/1.1" 200 -
```

## Credential Loading Order

The package loads credentials from the following sources, in order of priority:

1. **Environment variables** — `CERTORA_TOKEN`, `CERTORA_REFRESH_TOKEN`, and `CERTORA_USER`
2. **Credentials file** — `~/.certora/credentials.json` (or custom path)
3. **System keyring** — if the `keyring` extra is installed

If none of the sources provide valid credentials, the PKCE login flow is initiated.

### Environment Variables

You can provide credentials via environment variables. This is useful for CI/CD pipelines,
Docker containers, or remote machines where the PKCE browser flow is not available.

All three variables must be set:

| Variable                | Description                      |
| ----------------------- | -------------------------------- |
| `CERTORA_TOKEN`         | The Certora authentication token |
| `CERTORA_REFRESH_TOKEN` | The Certora refresh token        |
| `CERTORA_USER`          | The Certora user ID              |

Example:

```bash
export CERTORA_TOKEN="your-token"
export CERTORA_REFRESH_TOKEN="your-refresh-token"
export CERTORA_USER="your-user-id"
certora-login -e prod --no-save
```

When credentials are provided via environment variables, they take precedence over file
and keyring sources.

### Login Behaviour

The keyword arguments of `login()` can also be set via environment variables prefixed
`CERTORA_LOGIN_`. Explicitly-passed kwargs take precedence; env vars only apply when
the kwarg is left unset (sentinel `_NotSet`).

| Variable                   | Type | Default | Effect                                                |
| -------------------------- | ---- | ------- | ----------------------------------------------------- |
| `CERTORA_LOGIN_ENV`        | str  | `prod`  | Target environment (`prod`, `stg`, `dev`)             |
| `CERTORA_LOGIN_FORCE_FILE` | bool | `false` | Save credentials to file even if keyring is available |
| `CERTORA_LOGIN_SAVE`       | bool | `true`  | Persist credentials after login                       |
| `CERTORA_LOGIN_NO_BROWSER` | bool | `false` | Skip opening the system browser                       |
| `CERTORA_LOGIN_NO_PKCE`    | bool  | `false` | Skip the PKCE browser flow (use stored creds only)    |
| `CERTORA_LOGIN_TIMEOUT`    | float | `30.0`  | HTTP timeout (seconds); also drives the PKCE deadline |

Booleans are `True` for `"1"` or `"true"`, `False` for `"0"` or `"false"`
(case-insensitive). Any other value (including unset) uses the default. These env
vars only affect direct programmatic use of `login()` — the CLI passes kwargs
explicitly and therefore always wins.

## Limitations

The PKCE login flow is limited to localhost, which means that the user has to be on the
same machine where the package is running. For remote machines or CI/CD environments,
use environment variables (see [Credential Loading Order](#credential-loading-order)) or
copy the credentials file manually:

```console
certora-login --force-file && scp ~/.certora/credentials.json user@remote-machine:.certora/credentials.json
```

The refresh token will be valid for a month. After that, the user will have to login again.

[keyring]: https://github.com/jaraco/keyring
