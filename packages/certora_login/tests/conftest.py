# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""Pytest conftest."""

import tempfile
from collections.abc import Iterator
from logging import getLogger
from pathlib import Path
from unittest.mock import patch

import pytest
from flask import Flask, Response, make_response, request, url_for

from certora_login import constants, credentials
from certora_login.settings import settings

logger = getLogger(__name__)


@pytest.fixture(scope="session", autouse=True)
def app() -> Iterator[Flask]:
    """Create a Flask app for testing."""
    app = Flask(__name__)
    app.config["SERVER_NAME"] = "localhost"
    app.config["TESTING"] = True

    @app.route("/")
    def index() -> tuple[str, int]:
        logger.info("Called index")
        return "Hello, World!", 200

    @app.route("/login")
    def login() -> str:
        logger.info("Called login")
        return "Hello, World!"

    @app.route("/who-am-i")
    def who_am_i() -> Response:
        certora_token = request.cookies.get("certoraToken")
        refresh_token = request.cookies.get("certoraRefreshToken")

        resp = make_response('{"user_name": "test_user"}')

        if not certora_token or (certora_token and certora_token == "expired"):  # noqa: S105
            assert refresh_token, "Refresh token not found"

            resp.set_cookie("certoraToken", "new_token")

        return resp

    @app.route("/v1/auth/login-callback")
    def login_callback() -> Response:
        logger.info("Called login_callback")
        resp = make_response()
        resp.set_cookie("certoraToken", "test_token")
        resp.set_cookie("certoraRefreshToken", "test_refresh_token")
        resp.set_cookie("user", "test_user")
        return resp

    with app.app_context():
        yield app


@pytest.fixture(autouse=True)
def patch_settings() -> Iterator[None]:
    """Patch settings for testing."""
    base_url = url_for("index", _external=True).rstrip("/")

    with patch.dict(
        constants.SERVERS,
        {"dev": base_url, "stg": base_url, "prod": base_url},
    ):
        yield None


@pytest.fixture(autouse=True)
def credentials_file() -> Iterator[Path]:
    """Patch the credentials file."""
    with (
        tempfile.TemporaryDirectory() as tmpdir,
        patch.object(
            settings,
            "cred_file",
            Path(tmpdir) / "credentials.json",
        ),
        patch.object(credentials, "_KEYRING", new=False),
    ):
        yield Path(tmpdir) / "credentials.json"
