# AGENTS.md

`stoobly-agent` is a Python CLI that records, mocks, and tests HTTP(S) traffic through a mitmproxy-based proxy, and scaffolds apps that run those workflows locally or in Docker. This file is the main guide for coding agents; `.cursor/rules/` and `docs/` hold deeper notes on specific subsystems.

## Design principles

- Prefer SOLID and DRY principles.
- Follow existing project architecture and conventions.
- Prioritize maintainability, testability, and readability.

## Commands

Python 3.12+ (CI runs 3.12 to 3.15), managed with Poetry.

```bash
poetry install --with test,dev
make test                                   # everything except e2e
poetry run pytest stoobly_agent/test/path/to/file_test.py::TestClass::test_name
poetry run ruff check --target-version=py37 .
make test/e2e/workflow-cli                  # e2e; other e2e targets are in the Makefile
```

Docker e2e tests need Docker, a locally built `stoobly/agent:<major.minor>` image, and `example.com`, `my-httpbin.com`, `http.badssl.com`, and `assets` mapped to `127.0.0.1` in `/etc/hosts`. Run them only when changing scaffold Docker behaviour.

## Where things go

- CLI groups are `stoobly_agent/app/cli/<group>_cli.py`; the logic behind them lives in `app/cli/helpers/`, option types in `app/cli/types/`.
- Scaffold runtime code goes in `app/cli/scaffold/docker/` or `app/cli/scaffold/local/`, chosen by `app_config.runtime`. Shared logic stays in the base classes in `app/cli/scaffold/`.
- Tests mirror the source tree under `stoobly_agent/test/` and are named `*_test.py`.

## Rules that are easy to miss

- **CLI contracts:** every command group has an OpenCLI contract in `app/cli/<group>.opencli.yaml`. When you add, rename, or remove a command, option, or argument, update it; `opencli_interface_test.py` fails otherwise.
- **Lazy imports:** ruff bans module-level imports of `requests`, `mitmproxy`, `docker`, `openapi_core`, `dns`, and `cryptography` outside tests and migrations, to keep CLI startup fast. Import them inside the function that uses them.
- **Indentation:** source files use 2 spaces. Some tests use 4; match the file you are editing.
- **Version:** `VERSION` in `stoobly_agent/__init__.py` must match `version` in `pyproject.toml`. CI derives the Docker image tag from it.
- **Test isolation:** call `reset()` from `stoobly_agent/test/test_helper.py` (usually in a module-scoped fixture) so tests use a fresh `/tmp` data dir and never touch a real `.stoobly/`. Drive commands with `click.testing.CliRunner`; scaffold tests use the CLI invoker helpers under `test/app/cli/scaffold/`.

## Testing conventions

- Extend the existing hand-written tests next to the code you change. Do not add auto-generated snapshot or golden files.
- Never assert known-wrong behaviour. Write the test for the correct result and mark it `@pytest.mark.xfail(strict=True, reason='... (#<issue>)')`, naming the GitHub issue that tracks the bug. File one issue per bug.
- For commands with `--format`, test filtering, sorting, and selection mostly through `--format json`. Give each other format only tests for its rendering (layout, empty output).

## Scaffold concepts

- **App:** the scaffold directory (`--app-dir-path`), created by `scaffold app create`. Its runtime is `local` (processes on the host, the default) or `docker` (Docker Compose).
- **Service:** an upstream the app proxies, with a hostname, scheme, and port.
- **Workflow:** a mode the services run in. Core workflows are `develop`, `mock`, `record`, and `test`; custom ones are copied from them.
- **Namespace:** an isolated instance of a running workflow (`--namespace`, defaults to the workflow name). Its logs, PIDs, dotenv, and saved `up` options live under the app dir's `.stoobly/tmp/<namespace>/`.
- **Context dir:** the directory whose `.stoobly/` holds settings, data, and certs for a run (`--context-dir-path`). It can differ from the app dir. See `docs/context-dir-services.md`.

## Done means

- `make test` and ruff pass. CLI changes also update the OpenCLI contract and any affected doc in `docs/`.
- One GitHub issue per change. Branch `<issue-number>-<short-slug>`, PR links the issue (`Closes #<issue>`) with a short summary and a few bullets.
- PRs to `master` merge as squash commits through the merge queue; the required check is "Tests passed". Docs-only changes skip the test jobs.
