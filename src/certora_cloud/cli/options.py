# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""CLI option groups for Certora Cloud."""

from collections.abc import Callable
from functools import wraps
from pathlib import Path
from typing import Literal, get_args

import rich_click as click
from structlog.stdlib import get_logger

from certora_cloud.log import configure_logger
from certora_cloud.settings import settings
from certora_login.models import Env

logger = get_logger(__name__)


def common_options[T](func: Callable[..., T]) -> Callable[..., T]:
    """Add common options to commands."""

    @click.option(
        "-v",
        "--verbose",
        count=True,
        help="Enable verbose output. Use multiple times for increased verbosity."
        " `-v` is equal to `--log-level=DEBUG`, `-vv` will also enable logging for all"
        " imported modules.",
        panel="Logging Options",
    )
    @click.option(
        "-q",
        "--quiet",
        is_flag=True,
        help="Set logging to CRITICAL level, suppressing most output.",
        panel="Logging Options",
    )
    @click.option(
        "-l",
        "--log-level",
        type=click.Choice(["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]),
        show_default=True,
        help="Set the logging level. This option takes precedence over `-v` and `-q`",
        panel="Logging Options",
    )
    @click.option(
        "--disable-json",
        is_flag=True,
        help="Disable JSON logging output for non-TTY stream.",
        panel="Logging Options",
    )
    @click.option(
        "--log-output",
        type=click.Choice(["stdout", "stderr"]),
        default=settings.log_output,
        show_default=True,
        help="Set the logging output stream.",
        panel="Logging Options",
    )
    @wraps(func)
    def wrapped(
        *args: object,
        verbose: bool,
        quiet: bool,
        log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] | None,
        disable_json: bool,
        log_output: Literal["stdout", "stderr"],
        **kwargs: object,
    ) -> T:
        if log_level:
            settings.log_level = log_level
        elif verbose == 1:
            settings.log_level = "DEBUG"
        elif verbose > 1:
            settings.log_level = "DEBUG"
            settings.log_all_modules = True
        elif quiet:
            settings.log_level = "CRITICAL"

        configure_logger(
            log_level=settings.int_log_level,
            log_output=log_output,
            disable_json=disable_json,
            config_root_logger=settings.log_all_modules,
        )

        logger.debug("Settings", settings=settings)

        return func(*args, verbose=verbose, quiet=quiet, log_level=log_level, **kwargs)

    return wrapped


def env_option[T](func: Callable[..., T]) -> Callable[..., T]:
    """Add env parameter to the command."""

    @click.option(
        "-e",
        "--env",
        type=click.Choice(get_args(Env)),
        default="prod",
        show_default=True,
        help="Environment to login to (prod, stg, dev)",
        panel="Environment Options",
    )
    @wraps(func)
    def wrapped(
        *args: object,
        env: Env,
        **kwargs: object,
    ) -> T:
        settings.env = env
        return func(*args, env=env, **kwargs)

    return wrapped


def login_options[T](func: Callable[..., T]) -> Callable[..., T]:
    """Add login related options."""

    @click.option(
        "--force-file",
        is_flag=True,
        help="Save credentials to file even if keyring is available",
        panel="Login Options",
    )
    @click.option(
        "--no-save",
        is_flag=True,
        help="Do not save credentials",
        panel="Login Options",
    )
    @click.option(
        "-f",
        "--force-refresh",
        is_flag=True,
        help="Delete and refresh credentials",
        panel="Login Options",
    )
    @click.option(
        "--no-browser",
        is_flag=True,
        help="Do not open the browser for login."
        " Also available as `BROWSER=true` certora-cloud login",
        panel="Login Options",
    )
    @click.option(
        "--no-pkce",
        is_flag=True,
        help="Do not use the PKCE login flow (rely on stored credentials only).",
        panel="Login Options",
    )
    @wraps(func)
    def wrapped(
        *args: object,
        force_file: bool,
        no_save: bool,
        force_refresh: bool,
        no_browser: bool,
        no_pkce: bool,
        **kwargs: object,
    ) -> T:
        return func(
            *args,
            force_file=force_file,
            no_save=no_save,
            force_refresh=force_refresh,
            no_browser=no_browser,
            no_pkce=no_pkce,
            **kwargs,
        )

    return wrapped


def download_dir_option[T](func: Callable[..., T]) -> Callable[..., T]:
    """Add download directory option."""

    @click.option(
        "-d",
        "--download-dir",
        type=click.Path(file_okay=False, dir_okay=True, path_type=Path),
        default=settings.download_dir,
        help="Directory to download files to",
        show_default=True,
    )
    @wraps(func)
    def wrapped(*args: object, download_dir: Path | None, **kwargs: object) -> T:
        if download_dir is not None:
            settings.download_dir = download_dir
        return func(*args, download_dir=download_dir, **kwargs)

    return wrapped
