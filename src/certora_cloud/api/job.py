# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""APIs for managing jobs."""

import asyncio
from collections.abc import Iterable
from contextlib import nullcontext
from pathlib import Path
from uuid import UUID

import niquests
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    TextColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)
from structlog.stdlib import get_logger

from certora_cloud.exceptions import CertoraAPIError, CertoraDownloadError
from certora_cloud.settings import settings
from certora_login.constants import SERVERS
from certora_login.models import Env

from .http_client import get_async_session
from .models import GetJob
from .utils import async_download_file

logger = get_logger()


def job_base_urls(job_ids: Iterable[tuple[Env, UUID]]) -> list[str]:
    """Get the base URLs of Certora Cloud jobs."""
    return [f"{SERVERS[env]}/v1/domain/jobs/{job_id}" for env, job_id in job_ids]


def download_file_urls(
    job_ids: Iterable[tuple[Env, UUID]], file_path: str
) -> list[str]:
    """Get the download URLs of files from Certora Cloud jobs."""
    return [
        f"{SERVERS[env]}/v1/domain/jobs/{job_id}/f/{file_path}"
        for env, job_id in job_ids
    ]


def _get_path(job_id: UUID, file_name: str) -> Path:
    base = Path(str(job_id)) / file_name

    if file_name == "inputs":
        return base.with_suffix(".zip")
    if file_name == "outputs":
        return base.with_suffix(".tar.gz")

    return base


async def download_files(
    job_ids: Iterable[tuple[Env, UUID]],
    file_paths: list[str],
    *,
    use_progress: bool = True,
    skip_existing: bool = True,
    skip_same_etag: bool = False,
    verify_etag: bool = False,
) -> None:
    """Download files from Certora Cloud jobs."""
    session = get_async_session()

    progress: Progress | None = None
    if use_progress:
        progress = Progress(
            TextColumn("[bold blue]{task.fields[filename]}", justify="right"),
            BarColumn(bar_width=None),
            "[progress.percentage]{task.percentage:>3.1f}%",
            "•",
            DownloadColumn(),
            "•",
            TransferSpeedColumn(),
            "•",
            TimeRemainingColumn(),
        )

    crs = [
        async_download_file(
            url,
            settings.download_dir / p,
            session,
            progress=progress,
            task_id=progress.add_task("download", filename=p, start=False)
            if progress
            else None,
            verify_etag=verify_etag,
            skip_same_etag=skip_same_etag,
            skip_if_exists=skip_existing,
        )
        for filename in file_paths
        for url, (_, job_id) in zip(
            download_file_urls(job_ids, filename), job_ids, strict=True
        )
        if (p := _get_path(job_id, filename))
    ]

    failed = 0
    with progress or nullcontext():
        for task in asyncio.as_completed(crs):
            try:
                await task
            except CertoraDownloadError as e:
                msg = f"Download error: {e}"
                logger.error(msg)  # noqa: TRY400
                failed += 1
            except Exception:
                logger.exception("Error downloading file")
                failed += 1

    # Raise exception for click handler
    if failed > 0:
        msg = f"{failed} file(s) failed to download"
        raise CertoraDownloadError(msg)


async def cancel_job(env: Env, job_id: UUID) -> None:
    """Cancel a Certora Cloud job."""
    session = get_async_session()
    url = f"{SERVERS[env]}/v1/domain/jobs/{job_id}/cancel"
    resp = await session.post(url)
    try:
        resp.raise_for_status()
    except niquests.HTTPError as e:
        msg = f"Failed to cancel job {job_id}: {e}"
        raise CertoraAPIError(msg) from e


async def cancel_jobs(env_job_ids: Iterable[tuple[Env, UUID]]) -> None:
    """Cancel multiple Certora Cloud jobs."""
    session = get_async_session()

    reqs: dict[Env, list[UUID]] = {}

    for env, job_id in env_job_ids:
        reqs.setdefault(env, []).append(job_id)

    async def _post(env: Env, ids: list[UUID]) -> tuple[Env, niquests.Response]:
        """Post a cancel request, tagging the response with its env."""
        resp = await session.post(
            f"{SERVERS[env]}/v1/domain/jobs/cancel", json={"ids": ids}
        )
        return env, resp

    failed = 0
    failed_msgs: list[str] = []

    for task in asyncio.as_completed(
        [_post(env, job_ids) for env, job_ids in reqs.items()]
    ):
        env, resp = await task
        try:
            resp.raise_for_status()
        except niquests.HTTPError as e:
            msg = f"Failed to cancel jobs {env}: {e}"
            logger.error(msg)  # noqa: TRY400
            failed_msgs.append(msg)
            failed += 1
    if failed > 0:
        msg = f"{failed} job cancellation request(s) failed:\n" + "\n".join(failed_msgs)
        raise CertoraAPIError(msg)


async def get_jobs(job_ids: Iterable[tuple[Env, UUID]]) -> list[GetJob]:
    """Get multiple Certora Cloud jobs."""
    session = get_async_session()

    jobs: list[GetJob] = []

    for task in asyncio.as_completed(
        session.get(url) for url in job_base_urls(job_ids)
    ):
        resp = await task
        try:
            resp.raise_for_status()
            if not resp.content:
                msg = "Empty response received when getting job info."
                raise CertoraAPIError(msg)

            jobs.append(GetJob.model_validate_json(resp.content))
        except niquests.HTTPError as e:
            msg = f"Failed to get job info: {e}"
            logger.error(msg)  # noqa: TRY400

    return jobs
