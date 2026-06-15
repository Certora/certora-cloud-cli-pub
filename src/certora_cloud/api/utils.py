# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""API utility functions."""

from collections.abc import Callable
from http import HTTPStatus
from pathlib import Path
from typing import Any, Protocol

import aiofile
import niquests
from rich.progress import Progress, TaskID
from structlog.stdlib import get_logger

from certora_cloud.aws.s3 import calculate_s3_etag_async
from certora_cloud.exceptions import CertoraDownloadError
from certora_cloud.settings import settings

logger = get_logger(__name__)


class _DownloadCallback(Protocol):
    def __call__(self, task_id: TaskID, *, advance: int, **fields: Any) -> None: ...  # noqa: ANN401


def __empty_callback(task_id: TaskID, *, advance: int, **fields: Any) -> None: ...  # noqa: ANN401


def __empty_start_task(task_id: TaskID) -> None: ...


def _get_progress(
    task_id: TaskID | None = None,
    progress: Progress | None = None,
    content_length: int = 0,
) -> tuple[TaskID, _DownloadCallback, Callable[[TaskID], None]]:
    if task_id is None:
        task_id = TaskID(0)

    if progress is not None:
        progress.update(task_id, total=content_length)
        update: _DownloadCallback = progress.update
        start_task = progress.start_task
    else:
        update = __empty_callback
        start_task = __empty_start_task

    return task_id, update, start_task


async def async_download_file(
    url: str,
    output_path: Path,
    session: niquests.AsyncSession,
    *,
    task_id: TaskID | None = None,
    progress: Progress | None = None,
    verify_etag: bool = False,
    skip_same_etag: bool = False,
    skip_if_exists: bool = False,
) -> None:
    """Download a file from a URL to a specified path.

    Args:
        url (str): URL of the file to download.
        output_path (Path): Path to save the downloaded file.
        session (niquests.AsyncSession): Asynchronous session for making HTTP requests.
        task_id (TaskID | None, optional): Task ID for progress tracking.
            Defaults to None.
        progress (Progress | None, optional): Progress object for tracking download
            progress. Defaults to None.
        verify_etag (bool, optional): Whether to verify the ETag of the
            downloaded file. Defaults to False.
        skip_same_etag (bool, optional): Whether to skip the download if a file with the
            same ETag already exists at the output path. Defaults to False.
        skip_if_exists (bool, optional): Whether to skip the download if a file already
            exists at the output path. Defaults to False.

    Raises:
        CertoraDownloadError: If the ETag verification fails.

    """
    if skip_if_exists and output_path.exists():  # noqa: ASYNC240
        logger.debug(
            "Skipping download, file already exists",
            path=str(output_path),
        )
        task_id, p_update, p_start = _get_progress(task_id, progress, 0)
        p_start(task_id)
        f_name = output_path.relative_to(settings.download_dir)
        p_update(
            task_id,
            advance=0,
            filename=f"{f_name} (skipped - exists)",
        )
        return
    response = await session.get(url, stream=True)

    if not response.status_code or response.status_code >= HTTPStatus.BAD_REQUEST:
        logger.error(
            "Failed to download file",
            url=url,
            status_code=response.status_code,
            reason=response.reason,
        )
        if progress:
            task_id, p_update, p_start = _get_progress(task_id, progress)
            p_start(task_id)
            p_update(
                task_id,
                advance=0,
                filename=f"{output_path.name} (failed - {response.status_code} "
                f"{response.reason})",
            )
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)

    content_length = int(response.headers.get("Content-Length", 0))
    # S3 ETag header is the MD5 hash of the object
    etag: str = str(response.headers.get("ETag", ""))

    task_id, p_update, p_start = _get_progress(task_id, progress, content_length)

    if (
        skip_same_etag
        and etag
        and output_path.exists()  # noqa: ASYNC240
        and (await calculate_s3_etag_async(output_path) == etag)
    ):
        logger.debug(
            "Skipping download, file already exists with matching ETag",
            path=str(output_path),
        )
        f_name = output_path.relative_to(settings.download_dir)
        p_start(task_id)
        p_update(
            task_id,
            advance=content_length,
            filename=f"{f_name} (skipped - matching ETag)",
        )
        return

    logger.debug(
        "Downloading file",
        url=url,
        path=str(output_path),
        content_length=content_length,
    )

    async with aiofile.async_open(output_path, "wb") as afp:
        p_start(task_id)
        async for chunk in await response.iter_content():
            a = await afp.write(chunk)
            p_update(task_id, advance=a)

    if (
        verify_etag
        and etag
        and (n_etag := await calculate_s3_etag_async(output_path)) != etag
    ):
        msg = (
            f"ETag mismatch for {url}: expected {etag}, got {n_etag}."
            " If the file is correct, disable ETag verification."
        )
        raise CertoraDownloadError(msg)
