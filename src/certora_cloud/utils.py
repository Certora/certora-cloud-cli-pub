# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""Small utilities."""

from collections.abc import Callable


def copy_type[T](f: T) -> Callable[..., T]:  # noqa: ARG001
    """Small hack to maintain typing."""
    return lambda x: x
