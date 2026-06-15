# Certora Cloud CLI

Command-line tool for interacting with Certora Cloud services. Uses the PKCE login flow
from the `certora-login` package (vendored as a workspace member under
`packages/certora_login`) and stores credentials via `keyring`.

## Layout

This is a **uv workspace** with two packages:

- `src/certora_cloud/` — the top-level CLI (`certora-cloud` entry point)
- `packages/certora_login/` — low-level login + credential storage, depended on as a workspace package

## Build and Test

```bash
make install        # uv sync --all-packages --all-extras
make check          # lint (ruff/mypy/pyright/codespell via prek) + pytest
make fmt            # ruff --fix + ruff format
make type-check     # mypy + pyright
make pytest         # pytest with coverage
make coverage       # pytest --cov-report=html
make build          # uv build --all
```

## Code Standards

- **Type annotations:** required on every function (mypy runs over `src packages tests`)
- **Unions:** PEP 604 style (`X | Y`, not `Optional[X]` or `Union[X, Y]`)
- **Ruff:** `select = ["ALL"]` — read the rule before suppressing
- **Tests:** function-based pytest, no `unittest.TestCase`
- **Input validation:** Pydantic models at every external boundary
- **Logging:** `structlog` `BoundLogger` with `.bind()`, not f-strings
- **Async:** `asyncio_mode = "strict"` — every async test marks `@pytest.mark.asyncio`

## Plugins

The CLI discovers optional command groups through the `certora_cloud.plugins`
entry-point group. Any installed distribution exposing an entry point in that group
whose value is a `register(cli)` callable can add subcommands at startup (see
`cli/commands.py`). Sessions can likewise be extended via
`certora_cloud.api.http_client.register_session_configurator`.

## Quality Gates

Before opening a PR:

- [ ] `make fmt` is clean
- [ ] `make check` passes (lint + test)
- [ ] `uv lock` is up to date (`make lock-check`)
