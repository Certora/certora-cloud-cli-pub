# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""Models for Certora Cloud API responses and requests.

This module contains Pydantic models used for validating and
serializing/deserializing data exchanged with the Certora Cloud API.

It's not complete and may be extended in the future as needed or preferably
replaced with models from data-processors.
"""

from uuid import UUID

from pydantic import BaseModel


class GetJob(BaseModel):
    """Model for Get Job API response."""

    id: UUID
    job_status: str
    created_at: str
    output_url: str
    anonymous_key: str
    # Additional fields can be added as needed
