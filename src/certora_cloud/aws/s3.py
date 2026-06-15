# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""Utilities for interaction with AWS S3 service."""

import hashlib
from pathlib import Path
from typing import TYPE_CHECKING

import aiofile

if TYPE_CHECKING:
    from hashlib import _Hash
else:
    _Hash = object


def _get_final_etag(md5s: list[_Hash]) -> str:
    if len(md5s) < 1:
        return f'"{hashlib.md5().hexdigest()}"'  # noqa: S324

    if len(md5s) == 1:
        return f'"{md5s[0].hexdigest()}"'

    digests = b"".join(m.digest() for m in md5s)
    digests_md5 = hashlib.md5(digests)  # noqa: S324
    return f'"{digests_md5.hexdigest()}-{len(md5s)}"'


def calculate_s3_etag(file_path: Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    """Calculate the S3 ETag for a file.

    Note:
        This is an undocumented algorithm used by AWS S3 for multipart uploads.

    """
    md5s = []

    with file_path.open("rb") as fp:
        while True:
            data = fp.read(chunk_size)
            if not data:
                break
            md5s.append(hashlib.md5(data))  # noqa: S324

    return _get_final_etag(md5s)


async def calculate_s3_etag_async(
    file_path: Path, chunk_size: int = 8 * 1024 * 1024
) -> str:
    """Calculate the S3 ETag for a file asynchronously.

    Note:
        This is an undocumented algorithm used by AWS S3 for multipart uploads.

    """
    md5s = []

    async with aiofile.async_open(file_path, "rb") as afp:
        while True:
            data = await afp.read(chunk_size)
            if not data:
                break
            md5s.append(hashlib.md5(data))  # noqa: S324

    return _get_final_etag(md5s)
