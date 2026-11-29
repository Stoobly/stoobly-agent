import io
import os
import re
import sys

from stoobly_agent.app.cli.helpers.diff_scenario_print import print_scenario_diff

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text)


class _FakeScenario:
    def __init__(self, name, description, scenario_key):
        self.name = name
        self.description = description
        self._key = scenario_key
        self.requests = []

    def key(self):
        return self._key


class _FakeRequestSnapshot:
    def __init__(self, uuid, url="", path="/tmp/request_snap.yaml"):
        self.uuid = uuid
        self.path = path
        self._url = url

    def find_resource(self):
        return None

    @property
    def python_request(self):
        if not self._url:
            return None

        class _PyReq:
            def __init__(self, url):
                self.url = url

        return _PyReq(self._url)


class _FakeSnapshot:
    def __init__(self, metadata, scenario, request_snapshots=None):
        self.metadata = metadata
        self.metadata_path = "/tmp/scenario_snapshot_metadata"
        self.uuid = "15489e9e-9f87-4953-b3b7-352e867979ac"
        self._scenario = scenario
        self._request_snapshots = request_snapshots or []

    def find_resource(self):
        return self._scenario

    def iter_request_snapshots(self, handler):
        for request_snapshot in self._request_snapshots:
            handler(request_snapshot)


def _scenario_header(name="Test2", key="p0.i15489e9e9f874953b3b7352e867979ac"):
    path = os.path.relpath("/tmp/scenario_snapshot_metadata")
    return "\n".join(
        [
            f"### Scenario {name}",
            f"--- {path}",
            f"+++ {key}",
        ]
    )


def test_scenario_header_plain_name_when_only_description_differs():
    current = _FakeScenario(
        "Test2", "current-desc", "p0.i15489e9e9f874953b3b7352e867979ac"
    )
    snap = _FakeSnapshot({"name": "Test2", "description": "snapshot-desc"}, current)

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        # Description diff is emitted only when full=True (see print_scenario_diff).
        print_scenario_diff(snap, full=True, strict=True)
    finally:
        sys.stdout = old

    out = buf.getvalue()
    lines = out.splitlines()
    assert lines[0] == "### Scenario Test2"
    assert lines[1:3] == [
        f"--- {os.path.relpath('/tmp/scenario_snapshot_metadata')}",
        "+++ p0.i15489e9e9f874953b3b7352e867979ac",
    ]
    assert "~ Description" in out
    assert "=== Scenario metadata" not in out
    assert '"description"' not in out


def test_name_diff_is_on_first_line_no_description_section():
    current = _FakeScenario("Test2", "d", "p0.i15489e9e9f874953b3b7352e867979ac")
    snap = _FakeSnapshot({"name": "OldName", "description": "d"}, current)

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        print_scenario_diff(snap, full=False, strict=True)
    finally:
        sys.stdout = old

    out = buf.getvalue()
    assert "~ Description" not in out
    assert "OldName" in out
    assert "Test2" in out
    lines = out.splitlines()
    assert lines[0].startswith("### Scenario ")
    assert lines[1] == f"--- {os.path.relpath('/tmp/scenario_snapshot_metadata')}"
    assert lines[2] == "+++ p0.i15489e9e9f874953b3b7352e867979ac"


def test_name_and_description_diff_shows_description_section_only():
    current = _FakeScenario("NewN", "d2", "p0.i15489e9e9f874953b3b7352e867979ac")
    snap = _FakeSnapshot({"name": "OldN", "description": "d1"}, current)

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        print_scenario_diff(snap, full=True, strict=True)
    finally:
        sys.stdout = old

    out = buf.getvalue()
    assert "~ Description" in out
    assert "=== Scenario metadata" not in out
    assert os.path.relpath("/tmp/scenario_snapshot_metadata") in out


def test_request_removed_from_scenario_is_shown():
    current = _FakeScenario(
        "Test2", "d", "p0.i15489e9e9f874953b3b7352e867979ac"
    )
    snap = _FakeSnapshot(
        {"name": "Test2", "description": "d"},
        current,
        request_snapshots=[
            _FakeRequestSnapshot(
                "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                url="https://example.com/gone",
                path="/tmp/request_snap.yaml",
            )
        ],
    )

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        print_scenario_diff(snap, full=False, strict=True)
    finally:
        sys.stdout = old

    out = _strip_ansi(buf.getvalue())
    header = _scenario_header()
    assert header in out
    # One blank line between scenario header and first request — not two.
    assert f"{header}\n\n=== Request https://example.com/gone" in out
    assert f"{header}\n\n\n=== Request" not in out
    # --- = snapshot path (old), +++ = resource key (missing → Request not found)
    assert f"--- {os.path.relpath('/tmp/request_snap.yaml')}" in out
    assert "+++ Request not found" in out


def test_description_label_has_no_trailing_space_or_blank_after_last_section():
    current = _FakeScenario(
        "Test2", "current-desc", "p0.i15489e9e9f874953b3b7352e867979ac"
    )
    snap = _FakeSnapshot({"name": "Test2", "description": "snapshot-desc"}, current)

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        print_scenario_diff(snap, full=True, strict=True)
    finally:
        sys.stdout = old

    out = buf.getvalue()
    assert "~ Description\n" in out
    assert "~ Description \n" not in out
    # Diff body must not leave a trailing blank line after the last section.
    assert out.endswith("\n")
    assert not out.endswith("\n\n")


def test_full_skips_description_section_when_unchanged():
    """--full should not emit an empty ~ Description section (blank line after label)."""
    current = _FakeScenario(
        "Test2", "same", "p0.i15489e9e9f874953b3b7352e867979ac"
    )
    snap = _FakeSnapshot(
        {"name": "Test2", "description": "same"},
        current,
        request_snapshots=[
            _FakeRequestSnapshot(
                "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                url="https://example.com/gone",
                path="/tmp/request_snap.yaml",
            )
        ],
    )

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        print_scenario_diff(snap, full=True, strict=True)
    finally:
        sys.stdout = old

    out = _strip_ansi(buf.getvalue())
    assert "~ Description" not in out
    header = _scenario_header()
    assert f"{header}\n\n=== Request" in out
    assert not out.endswith("\n\n")


def test_description_then_request_has_single_blank_between_sections():
    current = _FakeScenario(
        "Test2", "current-desc\n", "p0.i15489e9e9f874953b3b7352e867979ac"
    )
    snap = _FakeSnapshot(
        {"name": "Test2", "description": "snapshot-desc\n"},
        current,
        request_snapshots=[
            _FakeRequestSnapshot(
                "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                url="https://example.com/gone",
                path="/tmp/request_snap.yaml",
            )
        ],
    )

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        print_scenario_diff(snap, full=True, strict=True)
    finally:
        sys.stdout = old

    out = _strip_ansi(buf.getvalue())
    # Label has no trailing space; exactly one blank line before the request block.
    assert "~ Description\n" in out
    assert "~ Description \n" not in out
    assert "\n\n\n=== Request" not in out
    assert "\n\n=== Request" in out
    assert not out.endswith("\n\n")
