# AGENTS.md

Tool-neutral guidance for any coding agent. `CLAUDE.md` imports this file; Cursor and others read it directly. Deeper topic guides are in `agent-docs/` (see the end of this file).

## Project map

Python CLI (Click). Entry point `stoobly_agent/cli.py`.

- Scaffold CLI: `stoobly_agent/app/cli/scaffold_cli.py`; app config: `stoobly_agent/app/cli/scaffold/app_config.py`
- Proxy interception: `stoobly_agent/app/proxy/intercept_handler.py`
- Docker workflows: `stoobly_agent/app/cli/scaffold/docker/workflow/builder.py`; local: `.../local/workflow/builder.py`; run command: `stoobly_agent/app/cli/scaffold/workflow_run_command.py`
- Tests: `stoobly_agent/test/`

## Commands

```bash
poetry install --with test,dev
make test                                   # everything except e2e; stops at the first failure
poetry run pytest stoobly_agent/test/path/to/file_test.py::TestClass::test_name
poetry run ruff check --target-version=py37 .
```

Most e2e targets (`make test/e2e/...`) need Docker and `/etc/hosts` entries; see `.github/workflows/tests.yaml`. Run them only when changing scaffold workflows or request logging.

## Rules that are easy to miss

- When you add, rename, or remove a CLI command, option, or argument, update its `app/cli/<group>.opencli.yaml` if the group has one. Tests catch missing entries but not stale ones. Register a new YAML file in `app/cli/helpers/opencli_resolve.py`.
- Import heavy modules (`requests`, `mitmproxy`, `docker`, ...) inside functions, not at module level, to keep CLI startup fast. Ruff enforces this.
- Most source files use 2-space indentation; match the file you are editing.
- Keep `VERSION` in `stoobly_agent/__init__.py` in sync with `pyproject.toml`.
- Tests call `reset()` from `stoobly_agent/test/test_helper.py` so they never touch a real `.stoobly/`, and drive commands with `click.testing.CliRunner`.

## Coding standards

- Max line length 88; `snake_case` functions/variables, `PascalCase` classes.
- Add type hints and Google-style docstrings (parameters, return values, exceptions) to functions and classes.
- Imports: absolute for modules more than 2 directories deep; remove unused ones; group stdlib, third-party, local. Use `from typing import TYPE_CHECKING` for imports that would be circular.
- Catch specific exception types, log errors with the `Logger` instance, return meaningful exit codes, and clean up resources in `finally`.
- Run commands with `subprocess.run()`. Stop processes gracefully (SIGTERM before SIGKILL), track PIDs of background processes, and remove PID files afterwards.
- Write tests for new functionality: descriptive names, success and failure cases, mock external dependencies.

## Safety and compliance

Never:
- delete files from the codebase, modify files outside the project, or access system files outside the workspace
- call external APIs without explicit permission
- modify or expose secrets, API keys, or sensitive configuration, or put credentials in code or logs
- store personal or sensitive data, or log it
- push code directly to production environments

Allowed: documenting and commenting code, generating code that follows these standards, refactoring, suggesting improvements, writing and modifying tests, and creating or modifying project files.

Also: log changes to the codebase, keep backward compatibility where possible, and test changes before suggesting them.

## Testing conventions

- Extend the existing hand-written tests. Do not add auto-generated snapshot or golden files.
- Never assert known-wrong behaviour. Test for the correct result and mark it `@pytest.mark.xfail(strict=True, reason='... (#<issue>)')`, naming the issue that tracks the bug.
- For commands with `--format`, test filtering and sorting through `--format json`; other formats get only rendering tests.

## Scaffold concepts

An **app** (`--app-dir-path`) has **services** that run in **workflows** (`develop`, `mock`, `record`, `test`, or copies of them), using the `local` (default) or `docker` runtime. Runtime-specific code goes in `app/cli/scaffold/local/` or `docker/`. A **namespace** (`--namespace`, defaults to the workflow name) is one running instance of a workflow, with its state under the app's `.stoobly/tmp/<namespace>/`. The **context dir** (`--context-dir-path`) holds the settings and data for a run and can differ from the app dir (`docs/context-dir-services.md`).

## Topic guides

Read these only when the task touches the topic.

- `agent-docs/cli-development.md`: read when adding or changing Click commands, options, or scaffold CLI flow (`stoobly_agent/app/cli/**`).
- `agent-docs/scaffolding-system.md`: read when working on scaffold builders, workflow run commands, or process management (`stoobly_agent/app/cli/scaffold/**`).
- `agent-docs/request-logging.md`: read when working on intercepted request logs or the `request log` / `scaffold request log` commands (`stoobly_agent/lib/intercepted_requests/**`).
