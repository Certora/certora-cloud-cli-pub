# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""CLI option group for Certora Cloud job."""

import re
import sys
from collections.abc import Callable
from functools import wraps
from uuid import UUID

import rich_click as click
import uvloop
from structlog.stdlib import get_logger

from certora_cloud.api.job import cancel_jobs, download_files, get_jobs
from certora_login.models import Env

from .options import common_options, download_dir_option, env_option

logger = get_logger(__name__)


@click.group()
def job() -> None:
    """Manage Certora Cloud jobs."""


JOB_STR_RE = re.compile(
    r"^(?P<env>prod|stg|dev):"
    r"(?P<job_id>([0-9a-f]{32})|([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}))"
)
PROVER_LINK_RE = re.compile(
    r"(?P<subdomain>vaas-dev|vaas-stg|prover)"
    r".*\.com.*?"
    r"/(?P<job_id>([0-9a-f]{32})|([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}))"
)


def _convert_job_string(raw_job_id: str, env: Env) -> tuple[Env, UUID]:
    raw_job_id = raw_job_id.strip().lower()
    job_env = env
    if res := JOB_STR_RE.search(raw_job_id):
        raw_job_id = res.group("job_id")
        match res.group("env"):
            case "prod":
                job_env = "prod"
            case "stg":
                job_env = "stg"
            case "dev":
                job_env = "dev"
            case _:
                msg = f"Unknown environment '{res.group('env')}' in job ID."
                raise click.UsageError(msg)
    elif res := PROVER_LINK_RE.search(raw_job_id):
        raw_job_id = res.group("job_id")
        match subdomain := res.group("subdomain"):
            case "prover":
                job_env = "prod"
            case "vaas-stg":
                job_env = "stg"
            case "vaas-dev":
                job_env = "dev"
            case _:
                msg = f"Unknown subdomain '{subdomain}' in job link."
                raise click.UsageError(msg)

    # Validate UUID format
    try:
        job_id = UUID(raw_job_id)
    except ValueError:
        msg = f"Invalid JOB_ID format: '{raw_job_id}'"
        raise click.UsageError(msg) from None

    return job_env, job_id


def job_options[T](func: Callable[..., T]) -> Callable[..., T]:
    """Add job related options."""

    @click.argument(
        "raw_job_ids",
        nargs=-1,
        type=str,
        help="""One or more job IDs.

\b
Job IDs can be provided as either:
- String UUIDs where job environment is inferred from the `--env` option.
- Links to a Prover jobs (e.g. https://prover.certora.com/output/1010/1d84e82255844ff4bdae3c7d92ad94af/). Job environment is inferred from the link domain.
- Job IDs with environment prefix (e.g. prod:1d84e82255844ff4bdae3c7d92ad94af, stg:..., dev:...).
        """,  # noqa: E501
    )
    @wraps(func)
    def wrapped(*args: object, raw_job_ids: list[str], env: Env, **kwargs: object) -> T:
        if not raw_job_ids and not sys.stdin.isatty():
            raw_job_ids = sys.stdin.read().split()

        if not raw_job_ids:
            msg = "At least one JOB_ID must be provided as argument or via stdin."
            raise click.UsageError(msg)

        job_ids = {_convert_job_string(raw_job_id, env) for raw_job_id in raw_job_ids}

        return func(*args, job_ids=job_ids, raw_job_ids=raw_job_ids, **kwargs)

    return wrapped


@job.command()
@common_options
@env_option
@job_options
def status(job_ids: list[UUID], **_: object) -> None:
    """Get the status of a Prover job."""
    click.echo(f"Getting status for job IDs: {job_ids}")


@job.command()
@common_options
@env_option
@job_options
@download_dir_option
@click.option(
    "-f",
    "--file-name",
    type=str,
    required=True,
    multiple=True,
    help="""Name of the file to download from the job.

\b
Supported values:
- `inputs` and `outputs` - will download the respective archive files.
- `file_path` - path to a specific file within the job's file system.
- `treeView/<path>` - file from the tree view directory structure (e.g. `treeView/treeViewStatus.json`, `treeView/rule_output_11.json`, etc.).
""",  # noqa: E501
)
@click.option(
    "--progress/--no-progress",
    is_flag=True,
    default=True,
    help="Disable progress bar during download.",
    show_default=True,
)
@click.option(
    "--skip-existing/--no-skip-existing",
    is_flag=True,
    default=True,
    help="Skip downloading files that already exist locally.",
    show_default=True,
)
@click.option(
    "--skip-same-etag/--download-same-etag",
    is_flag=True,
    default=True,
    help="Skip downloading files that have the same ETag as the local file.",
    show_default=True,
)
@click.option(
    "--verify-etag/--no-verify-etag",
    is_flag=True,
    default=False,
    help="Verify the ETag of downloaded files. As the ETag algorithm is not public and"
    " may change over time, it is not guaranteed to be reliable.",
    show_default=True,
)
def download(
    *,
    job_ids: set[tuple[Env, UUID]],
    file_name: list[str],
    progress: bool,
    skip_existing: bool,
    skip_same_etag: bool,
    verify_etag: bool,
    **_: object,
) -> None:
    """Download files from a Prover job."""
    logger.debug("Downloading files", job_ids=job_ids, file_name=file_name)
    uvloop.run(
        download_files(
            job_ids,
            file_name,
            use_progress=progress,
            skip_existing=skip_existing,
            skip_same_etag=skip_same_etag,
            verify_etag=verify_etag,
        )
    )


@job.command()
@common_options
@env_option
@job_options
def cancel(
    *,
    job_ids: set[tuple[Env, UUID]],
    **_: object,
) -> None:
    """Cancel a Prover job."""
    logger.debug("Canceling jobs", job_ids=job_ids)
    uvloop.run(cancel_jobs(job_ids))


@job.command()
@common_options
@env_option
@job_options
@click.option(
    "--with-anonymous-key/--without-anonymous-key",
    is_flag=True,
    default=False,
    help="Also output the anonymous Prover link for the job.",
    show_default=True,
)
def link(
    *,
    job_ids: set[tuple[Env, UUID]],
    with_anonymous_key: bool,
    **_: object,
) -> None:
    """Get the Prover links for a job ID."""
    jobs = uvloop.run(get_jobs(job_ids))
    for job in jobs:
        url = job.output_url
        if with_anonymous_key:
            url = f"{url}?anonymousKey={job.anonymous_key}"
        click.echo(url)
