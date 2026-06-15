# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""Exceptions for Certora Cloud CLI."""


class CertoraCloudError(Exception):
    """Base exception for Certora Cloud errors."""


class CertoraCloudAWSError(CertoraCloudError):
    """Exception for AWS-related errors in Certora Cloud."""


class CertoraCredentialsError(CertoraCloudError):
    """Exception for credential-related errors in Certora Cloud."""


class CertoraRuntimeError(CertoraCloudError):
    """Exception for runtime errors in Certora Cloud."""


class CertoraUpdateError(CertoraCloudError):
    """Exception for update errors in Certora Cloud."""


class CertoraAPIError(CertoraCloudError):
    """Exception for API errors in Certora Cloud."""


class CertoraDownloadError(CertoraCloudError):
    """Exception for download errors in Certora Cloud."""
