# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

import os
import time
from datetime import UTC, datetime
from pathlib import Path
from threading import Thread
from unittest.mock import patch

import httpx
import pytest
from pytest_mock import MockerFixture

from certora_login import constants, credentials, get_credentials, login, login_flow
from certora_login.exceptions import CertoraLoginRefreshError
from certora_login.login_flow import _env_bool, _resolve_login_kwargs
from certora_login.models import _NotSet
from certora_login.url_opener import _HTTP_TIMEOUT, get_url

_CERTORA_LOGIN_ENV_VARS = (
    "CERTORA_LOGIN_ENV",
    "CERTORA_LOGIN_FORCE_FILE",
    "CERTORA_LOGIN_SAVE",
    "CERTORA_LOGIN_NO_BROWSER",
    "CERTORA_LOGIN_NO_PKCE",
    "CERTORA_LOGIN_TIMEOUT",
)


def _pop_certora_login_env() -> None:
    """Remove every ``CERTORA_LOGIN_*`` env var from ``os.environ``.

    Call this inside a ``patch.dict("os.environ", ..., clear=False)`` block
    so the original environment is restored on exit.
    """
    for key in _CERTORA_LOGIN_ENV_VARS:
        os.environ.pop(key, None)


def test_credentials_from_env(credentials_file: Path) -> None:
    """Test loading credentials from environment variables."""
    assert not credentials_file.exists()
    assert get_credentials() is None

    env = {
        "CERTORA_TOKEN": "env_token",
        "CERTORA_REFRESH_TOKEN": "env_refresh_token",
        "CERTORA_USER": "env_user",
    }
    credentials.get_credentials.cache_clear()
    with patch.dict("os.environ", env):
        creds = get_credentials()

    assert creds is not None
    assert creds["certoraToken"] == "env_token"
    assert creds["certoraRefreshToken"] == "env_refresh_token"
    assert creds["user"] == "env_user"
    assert creds["timestamp"] == 0
    credentials.get_credentials.cache_clear()


def test_credentials_from_env_partial() -> None:
    """Test that partial env vars do not produce credentials."""
    credentials.get_credentials.cache_clear()
    with patch.dict("os.environ", {"CERTORA_TOKEN": "only_token"}, clear=True):
        creds = credentials._get_credentials_from_env()  # noqa: SLF001

    assert creds is None
    credentials.get_credentials.cache_clear()


def test_credentials_env_takes_priority(credentials_file: Path) -> None:
    """Test that env vars take priority over file credentials."""
    credentials.save_credentials(
        credentials.CertoraTokens(
            certoraToken="file_token",
            certoraRefreshToken="file_refresh_token",
            user="file_user",
            timestamp=123,
        ),
    )
    assert credentials_file.exists()

    env = {
        "CERTORA_TOKEN": "env_token",
        "CERTORA_REFRESH_TOKEN": "env_refresh_token",
        "CERTORA_USER": "env_user",
    }
    credentials.get_credentials.cache_clear()
    with patch.dict("os.environ", env):
        creds = get_credentials()

    assert creds is not None
    assert creds["certoraToken"] == "env_token"
    credentials.delete_credentials()


@pytest.mark.usefixtures("live_server")
def test_login(credentials_file: Path) -> None:
    """Test login function."""
    assert not credentials_file.exists()
    crds = get_credentials()
    assert crds is None

    res = httpx.get(constants.SERVERS["dev"])
    assert res.status_code == 200, res.text

    t = Thread(target=login, kwargs={"no_browser": True})

    t.start()

    res = httpx.get(
        f"http://localhost:{login_flow._CURRENT_PORT}/client/callback/login",  # noqa: SLF001
        params={"code": "1234"},
    )
    assert res.status_code == 200, res.text

    t.join()

    assert credentials_file.exists()
    assert get_credentials() is not None

    credentials.delete_credentials()
    assert not credentials_file.exists()


@pytest.mark.usefixtures("live_server")
def test_refresh(credentials_file: Path) -> None:
    """Test login function."""
    assert not credentials_file.exists()
    crds = get_credentials()
    assert crds is None

    credentials.save_credentials(
        credentials.CertoraTokens(
            certoraToken="expired",
            certoraRefreshToken="test_refresh_token",
            user="test_user",
            timestamp=0,
        ),
    )

    res = httpx.get(constants.SERVERS["dev"])
    assert res.status_code == 200, res.text

    login(no_browser=True)

    assert credentials_file.exists()
    new_creds = get_credentials()
    assert new_creds
    assert new_creds["certoraToken"] == "new_token"
    credentials.delete_credentials()


@pytest.mark.usefixtures("live_server")
def test_active(credentials_file: Path) -> None:
    """Test login function."""
    assert not credentials_file.exists()
    crds = get_credentials()
    assert crds is None

    credentials.save_credentials(
        credentials.CertoraTokens(
            certoraToken="test_token",
            certoraRefreshToken="test_refresh_token",
            user="test_user",
            timestamp=int(datetime.now(tz=UTC).timestamp()),
        ),
    )

    res = httpx.get(constants.SERVERS["dev"])
    assert res.status_code == 200, res.text

    login(no_browser=True)

    assert credentials_file.exists()
    new_creds = get_credentials()
    assert new_creds
    assert new_creds["certoraToken"] == "test_token"
    credentials.delete_credentials()


# ---------------------------------------------------------------------------
# CERTORA_LOGIN_* env-var resolution
# ---------------------------------------------------------------------------


def test_resolve_defaults_when_no_env_no_kwargs() -> None:
    """Neither kwargs nor env vars set: resolve to hardcoded defaults."""
    with patch.dict("os.environ", {}, clear=False):
        _pop_certora_login_env()
        resolved = _resolve_login_kwargs(
            _NotSet,
            force_file=_NotSet,
            save=_NotSet,
            no_browser=_NotSet,
            no_pkce=_NotSet,
            timeout=_NotSet,
        )

    assert resolved == ("prod", False, True, False, False, _HTTP_TIMEOUT)


def test_resolve_env_var_when_kwarg_unset() -> None:
    """Each CERTORA_LOGIN_* env var is honoured when the kwarg is _NotSet."""
    env = {
        "CERTORA_LOGIN_ENV": "stg",
        "CERTORA_LOGIN_FORCE_FILE": "true",
        "CERTORA_LOGIN_SAVE": "false",
        "CERTORA_LOGIN_NO_BROWSER": "1",
        "CERTORA_LOGIN_NO_PKCE": "true",
        "CERTORA_LOGIN_TIMEOUT": "17.5",
    }
    with patch.dict("os.environ", env, clear=False):
        resolved = _resolve_login_kwargs(
            _NotSet,
            force_file=_NotSet,
            save=_NotSet,
            no_browser=_NotSet,
            no_pkce=_NotSet,
            timeout=_NotSet,
        )

    # Tri-state _env_bool now parses "false" → False, so SAVE is turned off.
    assert resolved == ("stg", True, False, True, True, 17.5)


def test_resolve_save_false_via_env() -> None:
    """CERTORA_LOGIN_SAVE=false flips the default-True save flag to False."""
    with patch.dict("os.environ", {"CERTORA_LOGIN_SAVE": "false"}, clear=False):
        resolved = _resolve_login_kwargs(
            _NotSet,
            force_file=_NotSet,
            save=_NotSet,
            no_browser=_NotSet,
            no_pkce=_NotSet,
            timeout=_NotSet,
        )

    # resolved tuple is (env, force_file, save, no_browser, no_pkce, timeout)
    assert resolved[2] is False


def test_resolve_explicit_kwarg_overrides_env_var() -> None:
    """Explicit kwargs win even when env vars say otherwise."""
    env = {
        "CERTORA_LOGIN_ENV": "stg",
        "CERTORA_LOGIN_FORCE_FILE": "true",
        "CERTORA_LOGIN_SAVE": "true",
        "CERTORA_LOGIN_NO_BROWSER": "true",
        "CERTORA_LOGIN_NO_PKCE": "true",
        "CERTORA_LOGIN_TIMEOUT": "99",
    }
    with patch.dict("os.environ", env, clear=False):
        resolved = _resolve_login_kwargs(
            "dev",
            force_file=False,
            save=False,
            no_browser=False,
            no_pkce=False,
            timeout=5.0,
        )

    assert resolved == ("dev", False, False, False, False, 5.0)


def test_resolve_invalid_env_falls_back_to_prod() -> None:
    """Invalid CERTORA_LOGIN_ENV value falls back to the default 'prod'."""
    with patch.dict("os.environ", {"CERTORA_LOGIN_ENV": "prodd"}, clear=False):
        resolved = _resolve_login_kwargs(
            _NotSet,
            force_file=_NotSet,
            save=_NotSet,
            no_browser=_NotSet,
            no_pkce=_NotSet,
            timeout=_NotSet,
        )

    assert resolved[0] == "prod"


@pytest.mark.parametrize("value", ["1", "true", "True", "TRUE"])
@pytest.mark.parametrize("default", [True, False])
def test_env_bool_truthy(value: str, default: bool) -> None:  # noqa: FBT001
    """Recognised truthy values resolve to True regardless of default."""
    with patch.dict(
        "os.environ",
        {"CERTORA_LOGIN_TEST_FLAG": value},
        clear=False,
    ):
        assert _env_bool("CERTORA_LOGIN_TEST_FLAG", default=default) is True


@pytest.mark.parametrize("value", ["0", "false", "False", "FALSE"])
@pytest.mark.parametrize("default", [True, False])
def test_env_bool_falsy(value: str, default: bool) -> None:  # noqa: FBT001
    """Recognised falsy values resolve to False regardless of default."""
    with patch.dict(
        "os.environ",
        {"CERTORA_LOGIN_TEST_FLAG": value},
        clear=False,
    ):
        assert _env_bool("CERTORA_LOGIN_TEST_FLAG", default=default) is False


@pytest.mark.parametrize("value", ["", "yes", "no", "maybe"])
@pytest.mark.parametrize("default", [True, False])
def test_env_bool_unrecognised_uses_default(
    value: str,
    default: bool,  # noqa: FBT001
) -> None:
    """Unrecognised values fall back to the supplied default."""
    with patch.dict(
        "os.environ",
        {"CERTORA_LOGIN_TEST_FLAG": value},
        clear=False,
    ):
        assert _env_bool("CERTORA_LOGIN_TEST_FLAG", default=default) is default


@pytest.mark.parametrize("default", [True, False])
def test_env_bool_unset_returns_default(default: bool) -> None:  # noqa: FBT001
    """An unset variable falls back to the supplied default."""
    with patch.dict("os.environ", {}, clear=False):
        os.environ.pop("CERTORA_LOGIN_TEST_FLAG", None)
        assert _env_bool("CERTORA_LOGIN_TEST_FLAG", default=default) is default


# ---------------------------------------------------------------------------
# Timeout plumbing — AC #7
# ---------------------------------------------------------------------------


def test_pkce_login_deadline() -> None:
    """pkce_login raises CertoraLoginRefreshError when the deadline expires.

    With ``timeout=0.1`` the configured PKCE deadline is ``0.1 * 10 = 1 s``.
    No callback is sent, so the local server times out per-iteration; after the
    deadline elapses the loop exits and the function raises. The < 5 s wall
    clock assertion gives generous headroom for loaded CI.

    We patch ``SUPPORTED_PORTS`` to ``(0,)`` so the OS picks an ephemeral port
    — this isolates the test from any stale thread / TIME_WAIT state on the
    canonical ports (which can be held by an earlier ``test_login`` run that
    hit the known flake).
    """
    with patch.object(login_flow, "SUPPORTED_PORTS", (0,)):
        start = time.monotonic()
        with pytest.raises(CertoraLoginRefreshError) as exc_info:
            login_flow.pkce_login(timeout=0.1, no_browser=True)
        elapsed = time.monotonic() - start

    assert elapsed < 5, f"pkce_login took {elapsed:.2f}s — deadline not enforced"
    # The error message must distinguish deadline expiry from retry-limit exit
    # (both contain "deadline"; "expired" is unique to the deadline-expired path).
    assert "expired" in str(exc_info.value).lower()


def test_get_url_passes_timeout(mocker: MockerFixture) -> None:
    """get_url forwards its timeout kwarg into URL_OPENER.open."""
    mock_open = mocker.patch(
        "certora_login.url_opener.URL_OPENER.open",
        autospec=True,
    )
    # The context manager protocol on the returned mock — give it minimal
    # attributes so get_url can do its post-open bookkeeping without raising.
    mock_response = mocker.MagicMock()
    mock_response.read.return_value = b""
    mock_response.info.return_value.get_all.return_value = None
    mock_response.status = 200
    mock_open.return_value.__enter__.return_value = mock_response

    get_url("http://localhost/", timeout=7)

    # `timeout` is passed as a kwarg to URL_OPENER.open
    _, kwargs = mock_open.call_args
    assert kwargs.get("timeout") == 7


def test_resolve_login_kwargs_timeout_env() -> None:
    """CERTORA_LOGIN_TIMEOUT is parsed; invalid values fall back to 30.0."""
    # Set to a valid float
    with patch.dict("os.environ", {"CERTORA_LOGIN_TIMEOUT": "42"}, clear=False):
        resolved = _resolve_login_kwargs(
            _NotSet,
            force_file=_NotSet,
            save=_NotSet,
            no_browser=_NotSet,
            no_pkce=_NotSet,
            timeout=_NotSet,
        )
    assert resolved[5] == 42.0

    # Unset → default 30.0
    with patch.dict("os.environ", {}, clear=False):
        _pop_certora_login_env()
        resolved = _resolve_login_kwargs(
            _NotSet,
            force_file=_NotSet,
            save=_NotSet,
            no_browser=_NotSet,
            no_pkce=_NotSet,
            timeout=_NotSet,
        )
    assert resolved[5] == 30.0

    # Garbage → default
    with patch.dict(
        "os.environ", {"CERTORA_LOGIN_TIMEOUT": "not-a-number"}, clear=False
    ):
        resolved = _resolve_login_kwargs(
            _NotSet,
            force_file=_NotSet,
            save=_NotSet,
            no_browser=_NotSet,
            no_pkce=_NotSet,
            timeout=_NotSet,
        )
    assert resolved[5] == 30.0

    # Negative → default
    with patch.dict("os.environ", {"CERTORA_LOGIN_TIMEOUT": "-1"}, clear=False):
        resolved = _resolve_login_kwargs(
            _NotSet,
            force_file=_NotSet,
            save=_NotSet,
            no_browser=_NotSet,
            no_pkce=_NotSet,
            timeout=_NotSet,
        )
    assert resolved[5] == 30.0


def test_login_passes_timeout_to_pkce(
    credentials_file: Path,  # noqa: ARG001
    mocker: MockerFixture,
) -> None:
    """login() threads its resolved timeout into pkce_login."""
    fake_tokens = credentials.CertoraTokens(
        certoraToken="t",
        certoraRefreshToken="rt",
        user="u",
        timestamp=0,
    )
    mock_pkce = mocker.patch(
        "certora_login.login_flow.pkce_login",
        return_value=fake_tokens,
    )

    # credentials_file fixture starts empty and we don't set env creds, so the
    # stored-credentials branch is skipped and pkce_login runs.
    credentials.get_credentials.cache_clear()
    with patch.dict("os.environ", {}, clear=False):
        _pop_certora_login_env()
        # Strip CERTORA_TOKEN env so the env-creds path is also bypassed.
        for k in ("CERTORA_TOKEN", "CERTORA_REFRESH_TOKEN", "CERTORA_USER"):
            os.environ.pop(k, None)
        login(timeout=11, no_browser=True, save=False)

    _, kwargs = mock_pkce.call_args
    assert kwargs.get("timeout") == 11
    credentials.get_credentials.cache_clear()
