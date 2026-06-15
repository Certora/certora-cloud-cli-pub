# SPDX-FileCopyrightText: 2026 Certora Ltd.
#
# SPDX-License-Identifier: GPL-3.0-only

"""Settings."""

from pathlib import Path
from typing import Literal, Self

from platformdirs import (
    PlatformDirs,
    macos,
    unix,
)
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from certora_login.models import Env
from certora_login.settings import settings as cert_login_settings

APP_NAME = "certora"


_DEFAULT_PATH = Path(".JUST_FOR_CHECK")


class Settings(BaseSettings):
    """Application settings."""

    model_config = SettingsConfigDict(env_prefix="certora_")

    prefer_unix_file_structure: bool = True
    config_dir: Path = _DEFAULT_PATH
    cache_dir: Path = _DEFAULT_PATH
    download_dir: Path = _DEFAULT_PATH
    credentials_file: Path = _DEFAULT_PATH

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_all_modules: bool = False
    log_output: Literal["stdout", "stderr"] = "stderr"

    env: Env = "dev"

    @model_validator(mode="after")
    def _set_paths(self) -> Self:
        """Set directories based on the user's preference."""
        pl = PlatformDirs(appname=APP_NAME, ensure_exists=True)

        if self.prefer_unix_file_structure and isinstance(pl, macos.MacOS):
            u = unix.Unix(appname=APP_NAME, ensure_exists=True)
            config_dir = u.user_config_path
            cache_dir = u.user_cache_path
        else:
            config_dir = pl.user_config_path
            cache_dir = pl.user_cache_path

        self.config_dir = (
            config_dir if self.config_dir is _DEFAULT_PATH else self.config_dir
        )
        self.cache_dir = (
            cache_dir if self.cache_dir is _DEFAULT_PATH else self.cache_dir
        )
        self.download_dir = (
            pl.user_downloads_path
            if self.download_dir is _DEFAULT_PATH
            else self.download_dir
        )

        if self.credentials_file is _DEFAULT_PATH:
            self.credentials_file = self.config_dir / "credentials.json"

        cert_login_settings.cred_file = self.credentials_file

        return self

    @property
    def int_log_level(self) -> int:
        """Return int log level.

        Using logging.getLevelName(level) for string levels was an undocumented
        behavior that is considered a mistake:
         - https://docs.python.org/3/library/logging.html#logging.getLevelName
        """
        match self.log_level:
            case "DEBUG":
                return 10
            case "INFO":
                return 20
            case "WARNING":
                return 30
            case "ERROR":
                return 40
            case "CRITICAL":
                return 50


settings = Settings()
