# AGENTS.md

Deeper notes on specific subsystems live in `docs/` and `.cursor/rules/`.

## Commands

```bash
poetry install --with test,dev
make test                                   # everything except e2e
poetry run pytest stoobly_agent/test/path/to/file_test.py::TestClass::test_name
poetry run ruff check --target-version=py37 .
```

E2e targets (`make test/e2e/...`) need Docker and `/etc/hosts` entries; see `.github/workflows/tests.yaml`. Run them only when changing scaffold workflow behaviour.

## Rules that are easy to miss

- When you add, rename, or remove a CLI command, option, or argument, update `app/cli/<group>.opencli.yaml`; `opencli_interface_test.py` checks it.
- Import heavy modules (`requests`, `mitmproxy`, `docker`, ...) inside functions, not at module level, to keep CLI startup fast. Ruff enforces this.
- Source files use 2-space indentation; match the file you are editing.
- Keep `VERSION` in `stoobly_agent/__init__.py` in sync with `pyproject.toml`.
- Tests call `reset()` from `stoobly_agent/test/test_helper.py` so they never touch a real `.stoobly/`, and drive commands with `click.testing.CliRunner`.

## Testing conventions

- Extend the existing hand-written tests. Do not add auto-generated snapshot or golden files.
- Never assert known-wrong behaviour. Test for the correct result and mark it `@pytest.mark.xfail(strict=True, reason='... (#<issue>)')`, naming the issue that tracks the bug.
- For commands with `--format`, test filtering and sorting through `--format json`; other formats get only rendering tests.

## Scaffold concepts

An **app** (`--app-dir-path`) has **services** that run in **workflows** (`develop`, `mock`, `record`, `test`, or copies of them), using the `local` (default) or `docker` runtime. Runtime-specific code goes in `app/cli/scaffold/local/` or `docker/`. A **namespace** (`--namespace`, defaults to the workflow name) is one running instance of a workflow, with its state under the app's `.stoobly/tmp/<namespace>/`. The **context dir** (`--context-dir-path`) holds the settings and data for a run and can differ from the app dir (`docs/context-dir-services.md`).

## Pull requests

Each change has a GitHub issue. Name the branch `<issue-number>-<short-slug>` and link the issue from the PR (`Closes #<issue>`). PRs to `master` are squash-merged through the merge queue.
