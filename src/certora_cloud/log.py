# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""Logging configuration for Certora Cloud."""

import logging
import os
import sys
from typing import TYPE_CHECKING, Literal

import orjson
from structlog import BytesLoggerFactory, configure, make_filtering_bound_logger
from structlog.contextvars import merge_contextvars
from structlog.dev import ConsoleRenderer, _has_colors
from structlog.processors import (
    JSONRenderer,
    StackInfoRenderer,
    TimeStamper,
    add_log_level,
)
from structlog.stdlib import (
    BoundLogger,
    LoggerFactory,
    PositionalArgumentsFormatter,
    add_logger_name,
)

from certora_cloud.exceptions import CertoraRuntimeError

if TYPE_CHECKING:
    from collections.abc import Callable

    from structlog.typing import BindableLogger, Processor, WrappedLogger


def configure_logger(
    *,
    log_level: int,
    log_output: Literal["stdout", "stderr"],
    disable_json: bool = False,
    config_root_logger: bool = False,
) -> None:
    """Create simple logger configuration.

    We're using separate logging configurations for terminal and non-terminal outputs.
    If we're using this with TTY we're printing a user-friendly colored output to
    stderr. For non-TTY outputs we're printing JSON logs.

    In case we want to have this running in a cloud environment, we should set
    the log_output to "stdout" (https://12factor.net/logs).
    """
    processors: list[Processor] = [
        PositionalArgumentsFormatter(),
        merge_contextvars,
        add_log_level,
        StackInfoRenderer(),
    ]

    _no_colors = os.environ.get("NO_COLOR", "") != ""
    _force_colors = os.environ.get("FORCE_COLOR", "") != ""

    stream = sys.stderr if log_output == "stderr" else sys.stdout

    tty_available = stream is not None and hasattr(stream, "isatty") and stream.isatty()

    if disable_json or tty_available:
        processors.extend(
            (
                add_logger_name,
                TimeStamper(fmt="%Y-%m-%d %H:%M:%S", utc=False),
                ConsoleRenderer(
                    colors=not _no_colors
                    and (_force_colors or (_has_colors and tty_available)),
                    force_colors=_force_colors,
                ),
            )
        )
        wrapper_class: type[BindableLogger] = BoundLogger
        factory: Callable[..., WrappedLogger] = LoggerFactory()

        logger = logging.getLogger("certora_cloud")
        handler = logging.StreamHandler()
        formatter = logging.Formatter("%(message)s")
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(log_level)
        logger.propagate = False
    else:
        # sys.stdout / sys.stderr is only None in detached processes (pythonw,
        # daemons launched with stdio closed). `assert` is stripped under
        # `python -O`, so raise a real exception instead.
        if stream is None:
            msg = (
                f"sys.{log_output} is None — cannot configure JSON logging. "
                f"Run with stdio attached, switch log_output to the other stream, "
                f"or set disable_json=True."
            )
            raise CertoraRuntimeError(msg)
        wrapper_class = make_filtering_bound_logger(log_level)
        processors.extend(
            (
                TimeStamper(fmt="iso", utc=True),
                JSONRenderer(serializer=orjson.dumps),
            )
        )
        factory = BytesLoggerFactory(stream.buffer)

    if config_root_logger:
        logging.basicConfig(
            stream=stream,
            level=log_level,
            force=True,
        )

    configure(
        cache_logger_on_first_use=True,
        processors=processors,
        wrapper_class=wrapper_class,
        logger_factory=factory,
    )
