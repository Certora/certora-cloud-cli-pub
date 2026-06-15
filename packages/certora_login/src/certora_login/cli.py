# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""CLI for login to Certora CLI and save credentials."""

# pragma: no cover

import argparse
import logging
import sys

from .credentials import KeyringError, delete_credentials
from .login_flow import login
from .models import Env

logger = logging.getLogger(__name__)


def cli_login(
    *,
    env: Env,
    force_file: bool,
    no_save: bool,
    force_refresh: bool,
    no_browser: bool,
    no_pkce: bool,
) -> None:  # pragma: no cover
    """Login to Certora and save credentials."""
    if force_refresh:
        delete_credentials()

    login(
        env=env,
        force_file=force_file,
        save=not no_save,
        no_browser=no_browser,
        no_pkce=no_pkce,
    )


def main() -> None:  # pragma: no cover
    """Login to Certora and save credentials."""
    arg_parser = argparse.ArgumentParser(
        description="Login to Certora CLI and save credentials",
    )
    arg_parser.add_argument(
        "-e",
        "--env",
        type=str,
        default="prod",
        help="Environment to login to (prod, stg, dev)",
        choices=["prod", "stg", "dev"],
    )
    arg_parser.add_argument(
        "--force-file",
        action="store_true",
        help="Save credentials to file even if keyring is available",
    )
    arg_parser.add_argument(
        "--no-save",
        action="store_false",
        dest="save",
        help="Do not save credentials",
    )
    arg_parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Do not print output",
    )
    arg_parser.add_argument(
        "-f",
        "--force-refresh",
        action="store_true",
        help="Delete and refresh credentials",
    )
    # no browser
    arg_parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open the browser for login. "
        "Also available as `BROWSER=true` certora-login",
    )
    arg_parser.add_argument(
        "--no-pkce",
        action="store_true",
        help="Do not use PKCE login flow.",
    )
    args = arg_parser.parse_args()
    level = logging.ERROR if args.quiet else logging.INFO

    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    try:
        cli_login(
            env=args.env,
            force_file=args.force_file,
            no_save=not args.save,
            force_refresh=args.force_refresh,
            no_browser=args.no_browser,
            no_pkce=args.no_pkce,
        )
    except KeyringError as e:
        logger.error("Keyring error: %s - verify your keyring configuration", e)  # noqa: TRY400
        sys.exit(1)
