# Contributing to Stoobly Agent

Thanks for helping! Small, focused pull requests are the easiest to review and merge.

## Find something to work on

- [Good first issues](https://github.com/Stoobly/stoobly-agent/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) are a good place to start.
- Found a bug? [Open an issue](https://github.com/Stoobly/stoobly-agent/issues) with the steps to reproduce it.
- For a new feature or a large change, open an issue first so we can agree on the approach.

## Before you start on an issue

- Check that nobody is assigned and that no open PR is linked to the issue. If either is true, assume someone is already working on it and pick another issue.
- To claim a free issue, we'd prefer that you comment on it and wait to be assigned. Opening a PR linked to the issue also claims it.
- If there's no PR or update within 7 days of being assigned, we may give the issue to someone else. The same applies if your PR is waiting on you for 7 days. Need more time? Just leave a comment.
- We may close PRs that duplicate work already in progress.

## Set up

You need Python 3.12 or later and [Poetry](https://python-poetry.org/docs/#installation). Fork the repo, then:

```bash
git clone https://github.com/<your-username>/stoobly-agent.git
cd stoobly-agent
poetry install --with test,dev
poetry run stoobly-agent --help
```

## Test your change

Run the tests for the code you changed, then lint:

```bash
poetry run pytest stoobly_agent/test/path/to/file_test.py
poetry run ruff check --target-version=py37 .
```

To run everything except the end-to-end tests:

```bash
poetry run pytest -m "not e2e" stoobly_agent/test/
```

- Without Docker running, `test_service_delete` and `test_service_delete_https` fail with a Docker connection error. You can ignore those two.
- A few tests need internet access and fail if they can't reach `www.google.com`.
- You don't need to run the end-to-end tests. CI runs them on your PR.
- Running the tests may change `stoobly_agent/test/app/models/schemas/.stoobly/db/VERSION`. Don't commit that change.

## Make your change

- Add a test that fails without your fix. Extend the existing test files where you can.
- If you add, rename or remove a CLI command or option, update its `.opencli.yaml` file if it has one.
- Match the style of the file you're editing. Most files use 2-space indentation.

[AGENTS.md](AGENTS.md) has a map of the code and the full coding and testing conventions.

## Open a pull request

- Fix one issue per PR, and link it with `Fixes #123`.
- Say what changed, how you tested it and what you couldn't test.
- If this is your first PR here, CI starts after a maintainer approves the run.

### Using AI tools

AI tools are fine to use, as long as you:

- Understand the change and can explain it in review
- List the AI models or tools you used in the PR description, such as "Claude Code with Opus 5.6"

We may close PRs that were generated without meaningful human review.
