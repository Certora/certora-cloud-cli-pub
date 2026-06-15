# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""CLI definition for Certora Cloud."""

import os
from importlib.metadata import entry_points
from pathlib import Path
from typing import Literal

import click.exceptions as click_exceptions
import rich_click as click
from structlog.stdlib import get_logger

from certora_cloud._version import __version__
from certora_cloud.exceptions import CertoraCloudError
from certora_login import delete_credentials, login as _login
from certora_login.exceptions import CertoraLoginError
from certora_login.models import Env

from .job import job
from .options import common_options, env_option, login_options

logger = get_logger(__name__)

# Entry-point group through which optional plugins register additional
# command groups.
PLUGIN_ENTRY_POINT_GROUP = "certora_cloud.plugins"


class ExceptionHandler(click.RichGroup):
    """Exception handler for human-friendly error messages."""

    def invoke(self, ctx: click.Context) -> object:
        """Click invoke."""
        try:
            return super().invoke(ctx)
        except click_exceptions.ClickException:
            # Already a human-friendly Click error; let it propagate as-is.
            raise
        except CertoraLoginError as e:
            msg = f"Certora Login Error:\n{e}"
            raise click_exceptions.ClickException(msg) from e
        except CertoraCloudError as e:
            msg = f"Certora Cloud Error:\n{e}"
            raise click_exceptions.ClickException(msg) from e
        # Add handling for other expected exception.


@click.group(cls=ExceptionHandler)
@click.option(
    "--debug/--no-debug",
    "-d/-n",
    default=False,
    help="Enable debug mode.",
)
@click.version_option(
    __version__ if __version__ != "0.0.0" else None,
    package_name="certora-cloud",
)
def cli(*, debug: bool) -> None:
    """Certora Cloud CLI wrapper."""
    if debug:
        click.echo("Debug mode is on!")


# Register subcommands
cli.add_command(job)


def _load_plugins() -> None:
    """Register command groups exposed by installed plugins.

    Any installed distribution may expose an entry point in the
    ``certora_cloud.plugins`` group whose value is a ``register(cli)`` callable.
    A plugin can use this to attach additional command groups that are not part
    of the public CLI.
    """
    for ep in entry_points(group=PLUGIN_ENTRY_POINT_GROUP):
        try:
            ep.load()(cli)
        except Exception:  # noqa: BLE001 - a broken plugin must not kill the CLI
            logger.warning("Failed to load CLI plugin", plugin=ep.name, exc_info=True)


_load_plugins()


@cli.command()
@env_option
@common_options
@login_options
def login(
    *,
    env: Env,
    force_file: bool,
    no_save: bool,
    force_refresh: bool,
    no_browser: bool,
    no_pkce: bool,
    **_: object,
) -> None:
    """Login to Certora cloud environment."""
    if force_refresh:
        delete_credentials()

    _login(
        env=env,
        force_file=force_file,
        save=not no_save,
        no_browser=no_browser,
        no_pkce=no_pkce,
    )

    logger.info("Login successful.", env=env, force_file=force_file)


@cli.command()
@common_options
@click.option(
    "-t",
    "--export-type",
    type=click.Choice(["file", "env", "env-no-export"]),
    required=True,
    help="Export Certora cookies as either environment variables"
    " (`CERTORA_COOKIE_<cookie_name>`), or as cookie file compatible with both curl"
    " and wget.",
)
@click.option(
    "-o",
    "--output",
    type=str,
    required=False,
    help="Output file to save the exported cookies."
    " By default, output is printed to stdout (equivalent to '-').",
)
def export_cookies(
    *,
    export_type: Literal["file", "env", "env-no-export"],
    output: str | None,
    **_: object,
) -> None:
    """Export Certora cookies."""
    from certora_cloud.api.cookies import cookies_env, cookies_file  # noqa: PLC0415

    if export_type == "file":
        c = cookies_file()
    else:
        c = cookies_env(export=export_type == "env")

    if not output or output == "-":
        click.echo(c)
    else:
        Path(output).write_text(c)
        Path(output).chmod(0o600)


@cli.command()
@common_options
@click.option(
    "--shell",
    type=click.Choice(["auto", "bash", "zsh", "fish"]),
    required=True,
    help="Shell type to generate completion script for.",
    default="auto",
    show_default=True,
    show_choices=True,
)
def shell_completion(shell: str, **_: object) -> None:
    """Generate shell completion script for Certora Cloud CLI."""
    from rich.console import Console  # noqa: PLC0415

    if shell == "auto":
        shell = os.environ.get("SHELL", "")

    console = Console()

    if shell.endswith("bash"):
        rc_file = "~/.bashrc"
        shell = "bash"
    elif shell.endswith("zsh"):
        rc_file = "~/.zshrc"
        shell = "zsh"
    elif shell.endswith("fish"):
        rc_file = "~/.config/fish/completions/certora-cloud.fish"
        shell = "fish"
    else:
        msg = "Unsupported shell. Please specify the shell using the --shell option."
        raise click_exceptions.ClickException(msg)

    if shell in ("bash", "zsh"):
        dynamic = f'eval "$(_CERTORA_CLOUD_COMPLETE={shell}_source certora-cloud)"'
        static = f"""_CERTORA_CLOUD_COMPLETE={shell}_source certora-cloud > ~/.certora-cloud-complete.{shell}

# Source the file in "{rc_file}":

. ~/.certora-cloud-complete.{shell}"""  # noqa: E501
    else:  # fish
        dynamic = "_CERTORA_CLOUD_COMPLETE=fish_source certora-cloud | source"
        static = f"""# Save the script to "{rc_file}":
_CERTORA_CLOUD_COMPLETE=fish_source certora-cloud > {rc_file}"""

    text = f"""
For "{shell}", add one of the following to your "{rc_file}":

# Dynamic completion (executes every time a new shell is started)
{dynamic}

# Static completion (has to be regenerated on updates)
{static}"""

    for line in text.splitlines():
        if line.startswith("#"):
            console.print(line, style="dim")
        else:
            console.print(line)
