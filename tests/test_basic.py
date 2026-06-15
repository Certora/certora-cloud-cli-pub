# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""Basic tests."""

import certora_cloud


def test_version() -> None:
    """Test version."""
    assert certora_cloud.__version__ is not None
