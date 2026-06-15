# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""Login flow for Certora CLI."""

import base64
import errno
import hashlib
import math
import os
import re
import secrets
import socketserver
import time
import webbrowser
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from http.server import SimpleHTTPRequestHandler
from logging import getLogger
from typing import cast, get_args

from .constants import SERVERS, SUPPORTED_PORTS
from .credentials import convert_credentials, get_credentials, save_credentials
from .exceptions import CertoraLoginRefreshError, CertoraLoginValidationError
from .models import CertoraTokens, Env, _NotSet, _NotSetT, cookie_string
from .url_opener import _HTTP_TIMEOUT, get_url

CODE_RE = re.compile(r"code=([^&]+)")

_RETRY_LIMIT = 5
_REQUEST_TIMEOUT = 30
_PKCE_DEADLINE_FACTOR = 10
"""Multiplier applied to ``timeout`` to derive the PKCE wall-clock deadline."""

_CURRENT_PORT = 51352

logger = getLogger(__name__)


def generate_pkce_pair() -> tuple[str, str]:
    """Generate a PKCE pair for local login.

    Docs:
        https://oauth.net/2/pkce/

    Returns:
        tuple[str, str]: Code verifier and code challenge

    """
    code_verifier = secrets.token_urlsafe(96)
    hashed = hashlib.sha256(code_verifier.encode()).digest()
    encoded = base64.urlsafe_b64encode(hashed)
    code_challenge = encoded.decode()[:-1]

    return code_verifier, code_challenge


@contextmanager
def _bind_port(
    *,
    host: str | bytes = "",
    RequestHandlerClass: type[socketserver.BaseRequestHandler],  # noqa: N803
    bind_and_activate: bool = True,
) -> Generator[tuple[int, socketserver.TCPServer]]:
    """Bind to a port and yield the port and server.

    This function will try to bind to a port in `constants.SUPPORTED_PORTS` and yield
    the port and server. If the port is already in use, it will try the next one.

    Args:
        RequestHandlerClass (type[socketserver.BaseRequestHandler]): Request handler
        host (str | bytes, optional): Host. Defaults to "".
        bind_and_activate (bool, optional): If active server will automatically try to
            bind and activate. Defaults to True.

    Raises:
        OSError: If no ports are available

    Yields:
        Generator[tuple[int, socketserver.TCPServer]]: Port and server

    """
    # We need to use a global variable here because we need to keep track of the port
    # that was used in the context manager
    global _CURRENT_PORT  # noqa: PLW0603
    for i, port in enumerate(SUPPORTED_PORTS, 1):
        try:
            with socketserver.TCPServer(
                (host, port),
                RequestHandlerClass,
                bind_and_activate,
            ) as httpd:
                _CURRENT_PORT = port
                yield port, httpd
                break
        except OSError as e:  # pragma: no cover
            if e.errno == errno.EADDRINUSE and i < len(SUPPORTED_PORTS):
                logger.debug("Port %d already in use", port)
            else:
                raise


def get_login_url(
    code_challenge: str,
    *,
    host: str = "http://localhost",
    port: int | None = None,
    path: str = "/client/callback/login",
    env: Env = "prod",
) -> tuple[str, str]:
    """Get the login URL and callback URL.

    Args:
        code_challenge (str): PKCE code challenge
        host (str, optional): Callback host. Defaults to "http://localhost".
        port (int | None, optional): Callback port. Defaults to None.
        path (str, optional): Callback path. Defaults to "/client/callback/login".
        env (Literal["dev", "stg", "prod"], optional): Environment. Defaults to "prod".

    Returns:
        tuple[str, str]: Redirect URL and login URL

    """
    if host.startswith("http://") and host != "http://localhost":  # pragma: no cover
        msg = "Only http://localhost is supported"
        raise CertoraLoginValidationError(msg)

    redirect_url = f"{host}:{port}" if port else host

    if not path.startswith("/"):  # pragma: no cover
        path = f"/{path}"

    redirect_url = f"{redirect_url}{path}"

    login_url = (
        f"{SERVERS[env]}/login?redirect_uri={redirect_url}&"
        f"code_challenge_method=S256&code_challenge={code_challenge}"
    )
    return redirect_url, login_url


def get_login_callback_url(
    *,
    redirect_url: str,
    code: str,
    code_verifier: str,
    env: Env = "prod",
) -> str:
    """Get the login callback URL.

    Args:
        redirect_url (str): Redirect URL
        code (str): Response code
        code_verifier (str): PKCE code verifier
        env (Literal["dev", "stg", "prod"], optional): Environment. Defaults to "prod".

    Returns:
        str: Login callback URL

    """
    return (
        f"{SERVERS[env]}/v1/auth/login-callback?"
        f"code={code}&mode=local&"
        f"code_verifier={code_verifier}&"
        f"redirect_uri={redirect_url}"
    )


def _await_callback(
    httpd: socketserver.TCPServer,
    *,
    cert_token_dict: dict[str, str | int],
    deadline_sec: float,
) -> bool:
    """Drive ``httpd.handle_request`` until the callback fires or we give up.

    The loop has exactly three exit conditions, evaluated in this order on
    every iteration:

    1. ``cert_token_dict`` is populated → success path, exit normally.
    2. ``i >= _RETRY_LIMIT`` → exit and let the caller raise.
    3. The wall-clock deadline expires (``remaining <= 0``) → exit immediately
       and let the caller raise. We short-circuit *before* calling
       ``handle_request`` so we never pass a non-positive timeout to
       ``socketserver`` — its behavior with ``timeout <= 0`` is undefined and
       some implementations busy-loop.

    Args:
        httpd (socketserver.TCPServer): The bound local PKCE server.
        cert_token_dict (dict[str, str | int]): Mutable dict that the
            ``LoginHandler`` populates on a successful callback.
        deadline_sec (float): Wall-clock deadline (seconds from now) after
            which we stop waiting.

    Returns:
        bool: ``True`` if the deadline expired (used by the caller to
        distinguish the two failure modes), ``False`` otherwise.

    """
    deadline = time.monotonic() + deadline_sec
    i = 0
    while True:
        if cert_token_dict:
            return False
        if i >= _RETRY_LIMIT:
            return False
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return True
        httpd.timeout = remaining
        httpd.handle_request()
        i += 1
        logger.debug("handle_request returned, retry %d/%d", i, _RETRY_LIMIT)


def pkce_login(
    *,
    env: Env = "prod",
    no_browser: bool = False,
    timeout: float = _HTTP_TIMEOUT,
) -> CertoraTokens:
    """Login using PKCE flow.

    This function will start a local server to handle the login callback and open a
    browser window to the login page. It will then wait for the login to complete and
    return the credentials.

    A wall-clock deadline of ``timeout * _PKCE_DEADLINE_FACTOR`` seconds is
    enforced on the local callback server: if the user never completes the
    browser flow, the function raises rather than hanging indefinitely.

    Args:
        env (Literal["dev", "stg", "prod"], optional): Environment. Defaults to "prod".
        no_browser (bool, optional): Do not open the browser. Defaults to False.
        timeout (float, optional): Socket timeout (seconds) for outbound HTTP
            calls. Also drives the PKCE wall-clock deadline (``timeout *
            _PKCE_DEADLINE_FACTOR``). Defaults to :data:`_HTTP_TIMEOUT` (30 s).

    Returns:
        CertoraTokens: Certora tokens

    Raises:
        CertoraLoginRefreshError: If the retry limit is hit before any callback
            populates the token, or if the wall-clock deadline expires first.

    """
    code_verifier, code_challenge = generate_pkce_pair()
    cert_token_dict: dict[str, str | int] = {}

    class LoginHandler(SimpleHTTPRequestHandler):
        redirect_url: str = ""
        timeout = _REQUEST_TIMEOUT

        def _return_response(self, return_code: int, msg: bytes) -> None:
            self.send_response(return_code)
            self.send_header("Content-type", "text/html")
            self.end_headers()
            self.wfile.write(msg)

        def do_GET(self) -> None:
            if not self.path.startswith("/client/callback/login"):  # pragma: no cover
                self.send_response(404)
                return

            code_match = CODE_RE.search(self.path)
            if not code_match:  # pragma: no cover
                self._return_response(400, b"No Code In Auth Call")
                return

            log_url = get_login_callback_url(
                redirect_url=self.redirect_url,
                code=code_match.group(1),
                code_verifier=code_verifier,
                env=env,
            )
            logger.debug("Login callback url: %s", log_url)

            try:
                _, cert_cookies = get_url(log_url, timeout=timeout)
            except CertoraLoginValidationError:  # pragma: no cover
                self._return_response(400, b"Auth Call Failed")
                return

            cert_token_dict.update(cert_cookies)

            self._return_response(
                200,
                b"Login successful! You can close this window now.",
            )

    pkce_deadline_sec = timeout * _PKCE_DEADLINE_FACTOR

    with _bind_port(RequestHandlerClass=LoginHandler) as (port, httpd):
        # We can create the redirect_url here because we have the port
        LoginHandler.redirect_url, callback_url = get_login_url(
            code_challenge,
            host="http://localhost",
            port=port,
            path="/client/callback/login",
            env=env,
        )

        # Open the browser window
        logger.info("Callback url: %s", callback_url)
        if not no_browser:  # pragma: no cover
            webbrowser.open(callback_url)

        deadline_expired = _await_callback(
            httpd,
            cert_token_dict=cert_token_dict,
            deadline_sec=pkce_deadline_sec,
        )

    if not cert_token_dict:
        if deadline_expired:
            msg = (
                f"PKCE login deadline of {pkce_deadline_sec:.1f}s expired "
                f"before a callback completed."
            )
        else:
            msg = (
                f"PKCE login retry limit ({_RETRY_LIMIT}) hit before a "
                f"callback completed (deadline {pkce_deadline_sec:.1f}s)."
            )
        raise CertoraLoginRefreshError(msg)

    return convert_credentials(cert_token_dict)


def _who_am_i(
    credentials: CertoraTokens,
    *,
    env: Env = "prod",
    timeout: float = _HTTP_TIMEOUT,
) -> CertoraTokens | None:
    """Call /who-am-i for the current user.

    This endpoint is used to get the user information and refresh the token if needed.

    Args:
        credentials (CertoraTokens): Credentials
        env (Literal["dev", "stg", "prod"], optional): Environment. Defaults to "prod".
        timeout (float, optional): Socket timeout (seconds) for the HTTP call.
            Defaults to :data:`_HTTP_TIMEOUT` (30 s).

    Returns:
        CertoraTokens | None: Refreshed credentials or None if the refresh token is
            expired.

    """
    try:
        _, cookies = get_url(
            f"{SERVERS[env]}/who-am-i",
            cookies=cookie_string(credentials),
            timeout=timeout,
        )
    except CertoraLoginValidationError:
        return None

    token = cookies.get("certoraToken")

    if token:
        logger.info("Token refreshed successfully")
        credentials["certoraToken"] = token
        credentials["timestamp"] = int(datetime.now(tz=UTC).timestamp())

    return credentials


def _env_bool(name: str, *, default: bool) -> bool:
    """Parse a tri-state boolean from an environment variable.

    Recognised values (case-insensitive):

    - ``"1"`` or ``"true"`` → ``True``
    - ``"0"`` or ``"false"`` → ``False``
    - unset, empty, or anything else → ``default``

    The tri-state behaviour means env vars can both enable and disable a
    flag — important for kwargs whose hardcoded default is ``True``
    (e.g. ``CERTORA_LOGIN_SAVE``).

    Args:
        name (str): Environment variable name.
        default (bool): Fallback when the variable is unset or unrecognised.

    Returns:
        bool: Parsed boolean.

    """
    val = os.environ.get(name)
    if val is None:
        return default
    lowered = val.lower()
    if lowered in ("1", "true"):
        return True
    if lowered in ("0", "false"):
        return False
    return default


def _env_float(name: str, *, default: float) -> float:
    """Parse a positive finite float from an environment variable.

    Unset, empty, unparsable, non-finite (``nan`` / ``inf``), or non-positive
    values all fall back to ``default``. Note ``math.isfinite`` is required to
    catch ``NaN`` — the naive ``val <= 0`` check would let it through.

    Args:
        name (str): Environment variable name.
        default (float): Fallback when the variable is unset or invalid.

    Returns:
        float: Parsed positive finite float, or ``default``.

    """
    val = os.environ.get(name)
    if val is None or val == "":
        return default
    try:
        parsed = float(val)
    except ValueError:
        return default
    if not math.isfinite(parsed) or parsed <= 0:
        return default
    return parsed


def _env_choice(name: str, choices: tuple[str, ...], *, default: str) -> str:
    """Resolve an environment variable against an allow-list of choices.

    Args:
        name (str): Environment variable name.
        choices (tuple[str, ...]): Allowed values.
        default (str): Fallback when the variable is unset or unrecognised.

    Returns:
        str: The env value if it is in ``choices``, otherwise ``default``.

    """
    val = os.environ.get(name)
    if val is not None and val in choices:
        return val
    return default


def _resolve_login_kwargs(
    env: Env | _NotSetT,
    *,
    force_file: bool | _NotSetT,
    save: bool | _NotSetT,
    no_browser: bool | _NotSetT,
    no_pkce: bool | _NotSetT,
    timeout: float | _NotSetT,
) -> tuple[Env, bool, bool, bool, bool, float]:
    """Resolve ``login()`` kwargs against ``CERTORA_LOGIN_*`` env vars.

    For each kwarg, the precedence is: explicit caller value > env var >
    hardcoded default. Env vars only apply when the kwarg is ``_NotSet``.

    Explicit caller values are trusted — no re-validation. Passing
    ``login(timeout=0)`` or ``login(timeout=-1)`` is caller error and has
    undefined behavior; env-var values, by contrast, are validated by
    :func:`_env_float`.

    Args:
        env (Env | _NotSetT): Caller-supplied environment, or ``_NotSet``.
        force_file (bool | _NotSetT): Caller-supplied flag, or ``_NotSet``.
        save (bool | _NotSetT): Caller-supplied flag, or ``_NotSet``.
        no_browser (bool | _NotSetT): Caller-supplied flag, or ``_NotSet``.
        no_pkce (bool | _NotSetT): Caller-supplied flag, or ``_NotSet``.
        timeout (float | _NotSetT): Caller-supplied timeout, or ``_NotSet``.

    Returns:
        tuple[Env, bool, bool, bool, bool, float]: Resolved
            ``(env, force_file, save, no_browser, no_pkce, timeout)``.

    """
    env_choices: tuple[str, ...] = get_args(Env)

    resolved_env: Env = (
        env
        if not isinstance(env, _NotSetT)
        else cast(
            "Env",
            _env_choice("CERTORA_LOGIN_ENV", env_choices, default="prod"),
        )
    )
    resolved_force_file = (
        force_file
        if not isinstance(force_file, _NotSetT)
        else _env_bool("CERTORA_LOGIN_FORCE_FILE", default=False)
    )
    resolved_save = (
        save
        if not isinstance(save, _NotSetT)
        else _env_bool("CERTORA_LOGIN_SAVE", default=True)
    )
    resolved_no_browser = (
        no_browser
        if not isinstance(no_browser, _NotSetT)
        else _env_bool("CERTORA_LOGIN_NO_BROWSER", default=False)
    )
    resolved_no_pkce = (
        no_pkce
        if not isinstance(no_pkce, _NotSetT)
        else _env_bool("CERTORA_LOGIN_NO_PKCE", default=False)
    )
    resolved_timeout = (
        timeout
        if not isinstance(timeout, _NotSetT)
        else _env_float("CERTORA_LOGIN_TIMEOUT", default=_HTTP_TIMEOUT)
    )

    return (
        resolved_env,
        resolved_force_file,
        resolved_save,
        resolved_no_browser,
        resolved_no_pkce,
        resolved_timeout,
    )


def login(
    env: Env | _NotSetT = _NotSet,
    *,
    force_file: bool | _NotSetT = _NotSet,
    save: bool | _NotSetT = _NotSet,
    no_browser: bool | _NotSetT = _NotSet,
    no_pkce: bool | _NotSetT = _NotSet,
    timeout: float | _NotSetT = _NotSet,
) -> CertoraTokens:
    """Login to Certora.

    This function will try to get the credentials from the keyring and refresh the token
    if possible. If the token is invalid or not available, it will start the PKCE login
    flow.

    Any kwarg left as ``_NotSet`` (the default) falls back to the matching
    ``CERTORA_LOGIN_<NAME>`` environment variable, and finally to the hardcoded
    default. Explicit caller-supplied values always take precedence — env vars
    only apply when the kwarg is ``_NotSet``.

    Recognised env vars: ``CERTORA_LOGIN_ENV``, ``CERTORA_LOGIN_FORCE_FILE``,
    ``CERTORA_LOGIN_SAVE``, ``CERTORA_LOGIN_NO_BROWSER``,
    ``CERTORA_LOGIN_NO_PKCE``, ``CERTORA_LOGIN_TIMEOUT``.

    Args:
        env (Env | _NotSetT, optional): Target environment. Defaults to
            ``_NotSet``, which falls back to ``CERTORA_LOGIN_ENV`` (if set to
            one of ``"prod"``/``"stg"``/``"dev"``) then to ``"prod"``.
        force_file (bool | _NotSetT, optional): Force saving to file even if
            keyring is available. Defaults to ``_NotSet``, which falls back to
            ``CERTORA_LOGIN_FORCE_FILE`` then to ``False``.
        save (bool | _NotSetT, optional): Save the credentials. Defaults to
            ``_NotSet``, which falls back to ``CERTORA_LOGIN_SAVE`` then to
            ``True``.
        no_browser (bool | _NotSetT, optional): Do not open the browser.
            Defaults to ``_NotSet``, which falls back to
            ``CERTORA_LOGIN_NO_BROWSER`` then to ``False``.
        no_pkce (bool | _NotSetT, optional): Do not use PKCE login flow.
            Defaults to ``_NotSet``, which falls back to
            ``CERTORA_LOGIN_NO_PKCE`` then to ``False``.
        timeout (float | _NotSetT, optional): Socket timeout (seconds) for
            outbound HTTP calls. Also drives the PKCE wall-clock deadline
            (``timeout * _PKCE_DEADLINE_FACTOR``, factor 10 → default 5 min).
            Defaults to ``_NotSet``, which falls back to
            ``CERTORA_LOGIN_TIMEOUT`` then to ``30.0``. Explicit caller values
            are trusted — passing a non-positive or non-finite value is caller
            error and has undefined behavior.

    Returns:
        CertoraTokens: Certora tokens

    """
    (
        resolved_env,
        resolved_force_file,
        resolved_save,
        resolved_no_browser,
        resolved_no_pkce,
        resolved_timeout,
    ) = _resolve_login_kwargs(
        env,
        force_file=force_file,
        save=save,
        no_browser=no_browser,
        no_pkce=no_pkce,
        timeout=timeout,
    )

    credentials = get_credentials()

    if credentials:
        credentials = _who_am_i(credentials, env=resolved_env, timeout=resolved_timeout)

    if not credentials and not resolved_no_pkce:
        credentials = pkce_login(
            env=resolved_env,
            no_browser=resolved_no_browser,
            timeout=resolved_timeout,
        )

    if not credentials:
        msg = "Failed to obtain or refresh credentials"
        raise CertoraLoginRefreshError(msg)

    if resolved_save:
        save_credentials(credentials, force_file=resolved_force_file)

    return credentials
