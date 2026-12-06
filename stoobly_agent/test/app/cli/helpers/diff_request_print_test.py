import io
import os
import re
import sys
import types

import pytest

from stoobly_agent.app.cli.helpers.diff_request_print import (
    RequestDiffAnalysis,
    analyze_request_diff,
    emit_labeled_diff,
    emit_request_diff,
    print_request_diff,
)

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text)


class _StubPythonRequest:
    def __init__(self, url=None, data=None, headers=None, method=None):
        self.url = url
        self.data = data
        self.headers = headers
        self.method = method


class _StubPythonResponse:
    def __init__(self, content=None, headers=None):
        self.content = content
        self.headers = headers


class _StubSnapshot:
    def __init__(self, uuid="u-1", path="/tmp/snap", py_req=None, py_res=None):
        self.uuid = uuid
        self.path = path
        self._py_req = py_req
        self._py_res = py_res
        self.request = b"RAW"  # non-None sentinel

    @property
    def python_request(self):
        return self._py_req

    @property
    def python_response(self):
        return self._py_res


class _StubCurrentReq:
    def __init__(
        self,
        url=None,
        body=None,
        headers=None,
        res_content=None,
        res_headers=None,
        method=None,
    ):
        self.url = url
        self.method = method
        # Simulate minimal surface used in diff_request_print:
        self.raw = None
        # Attach a tiny adapter-compatible shape by monkeypatching via attributes accessed later
        self._body = body
        self._headers = headers
        # Provide response adapter factory compatible shape
        self._res = types.SimpleNamespace(
            content=res_content,
            headers=res_headers,
        )

    def key(self):
        return "p0.i00000000000000000000000000000000"

    @property
    def response(self):
        # OrmResponseAdapterFactory(...) only needs a truthy object; contents accessed later
        return self._res


@pytest.mark.parametrize(
    "snap_body,cur_body,expected_any",
    [
        ("abc", None, True),  # one-sided: current missing
        (None, "abc", True),  # one-sided: snapshot missing
        ("abc", "xyz", True),  # different
        ("", "", False),  # both empty
        (None, None, False),  # both missing
    ],
)
def test_request_body_one_sided_and_diff_detection(
    snap_body, cur_body, expected_any, monkeypatch
):
    # Build snapshot/current with only request bodies differing
    snapshot = _StubSnapshot(py_req=_StubPythonRequest(url="u", data=snap_body))
    current = _StubCurrentReq(url="u", body=cur_body)
    current.raw = b"X"  # trigger raw adapter path

    # Monkeypatch OrmResponseAdapterFactory().python_response() to return None (no response diff)
    from stoobly_agent.app.models.adapters.orm import OrmResponseAdapterFactory

    class _FakeRespAdapter:
        def __init__(self, *_args, **_kwargs):
            pass

        def python_response(self):
            return None

    monkeypatch.setattr(
        "stoobly_agent.app.models.adapters.orm.OrmResponseAdapterFactory",
        _FakeRespAdapter,
    )

    # Monkeypatch RawHttpRequestAdapter to supply the current request body without needing a real raw HTTP request
    class _FakeRawReqAdapter:
        def __init__(self, raw):
            self.body = cur_body
            self.headers = None
            self.url = current.url

    monkeypatch.setattr(
        "stoobly_agent.app.models.adapters.raw_http_request_adapter.RawHttpRequestAdapter",
        _FakeRawReqAdapter,
    )

    # Capture stdout to ensure printing occurs only when expected
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        any_diffs = print_request_diff(snapshot, current, full=True)
    finally:
        sys.stdout = old
    out = buf.getvalue()

    assert any_diffs is expected_any
    if expected_any:
        assert "~ Request body" in out
    else:
        assert out == ""


def test_method_diff_printed_when_full(monkeypatch):
    snapshot = _StubSnapshot(
        py_req=_StubPythonRequest(url="http://u", data="same", method="GET"),
    )
    current = _StubCurrentReq(url="http://u", body="same", method="POST")
    current.raw = b"X"

    from stoobly_agent.app.models.adapters.orm import OrmResponseAdapterFactory

    class _FakeRespAdapter:
        def __init__(self, *_args, **_kwargs):
            pass

        def python_response(self):
            return None

    monkeypatch.setattr(
        "stoobly_agent.app.models.adapters.orm.OrmResponseAdapterFactory",
        _FakeRespAdapter,
    )

    class _FakeRawReqAdapter:
        def __init__(self, raw):
            self.body = "same"
            self.headers = None
            self.url = "http://u"
            self.method = "POST"

    monkeypatch.setattr(
        "stoobly_agent.app.models.adapters.raw_http_request_adapter.RawHttpRequestAdapter",
        _FakeRawReqAdapter,
    )

    analysis = analyze_request_diff(snapshot, current)
    assert analysis is not None
    assert analysis.method_has_diff is True
    assert analysis.snapshot_method == "GET"
    assert analysis.current_method == "POST"

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        any_diffs = print_request_diff(snapshot, current, full=True)
    finally:
        sys.stdout = old
    out = buf.getvalue()

    assert any_diffs is True
    assert "~ Method" not in out
    lines = out.splitlines()
    request_line = _strip_ansi(lines[0])
    assert request_line.startswith("=== Request ")
    assert "GET" in request_line
    assert "POST" in request_line
    assert "http://u" in request_line
    key = "p0.i00000000000000000000000000000000"
    path = os.path.relpath("/tmp/snap")
    assert lines[1:3] == [f"--- {key}", f"+++ {path}"]


def test_method_only_diff_detected_without_full(monkeypatch):
    snapshot = _StubSnapshot(
        py_req=_StubPythonRequest(url="http://u", method="GET"),
    )
    current = _StubCurrentReq(url="http://u", method="PUT")

    class _FakeRespAdapter:
        def __init__(self, *_args, **_kwargs):
            pass

        def python_response(self):
            return None

    monkeypatch.setattr(
        "stoobly_agent.app.models.adapters.orm.OrmResponseAdapterFactory",
        _FakeRespAdapter,
    )

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        any_diffs = print_request_diff(snapshot, current, full=False)
    finally:
        sys.stdout = old
    out = buf.getvalue()

    assert any_diffs is True
    assert "~ Snapshot Path" not in out
    assert "~ Method" not in out
    # Header: request line, then --- resource key and +++ snapshot path
    lines = out.splitlines()
    request_line = _strip_ansi(lines[0])
    assert request_line.startswith("=== Request ")
    assert "http://u" in request_line
    assert "GET" in request_line
    assert "PUT" in request_line
    key = "p0.i00000000000000000000000000000000"
    path = os.path.relpath("/tmp/snap")
    assert lines[1:3] == [f"--- {key}", f"+++ {path}"]


def test_url_diff_sets_any_diffs_true_and_prints(monkeypatch):
    snapshot = _StubSnapshot(py_req=_StubPythonRequest(url="http://a"))
    current = _StubCurrentReq(url="http://b")

    # Ensure no response present
    from stoobly_agent.app.models.adapters.orm import OrmResponseAdapterFactory

    class _FakeRespAdapter:
        def __init__(self, *_args, **_kwargs):
            pass

        def python_response(self):
            return None

    monkeypatch.setattr(
        "stoobly_agent.app.models.adapters.orm.OrmResponseAdapterFactory",
        _FakeRespAdapter,
    )

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        any_diffs = print_request_diff(snapshot, current, full=False)
    finally:
        sys.stdout = old
    out = buf.getvalue()

    assert any_diffs is True
    lines = out.splitlines()
    assert lines[0].startswith("=== Request ")
    assert "http://b" in lines[0]
    key = "p0.i00000000000000000000000000000000"
    path = os.path.relpath("/tmp/snap")
    assert lines[1:3] == [f"--- {key}", f"+++ {path}"]
    assert "~ Snapshot Path" not in out


def test_request_headers_diff_printed_when_full(monkeypatch):
    h_snap = {"Content-Type": "application/json"}
    h_cur = {"Content-Type": "text/plain"}
    snapshot = _StubSnapshot(
        py_req=_StubPythonRequest(url="http://u", data="same", headers=h_snap),
    )
    current = _StubCurrentReq(url="http://u", body="same", headers=h_cur)
    current.raw = b"X"

    from stoobly_agent.app.models.adapters.orm import OrmResponseAdapterFactory

    class _FakeRespAdapter:
        def __init__(self, *_args, **_kwargs):
            pass

        def python_response(self):
            return None

    monkeypatch.setattr(
        "stoobly_agent.app.models.adapters.orm.OrmResponseAdapterFactory",
        _FakeRespAdapter,
    )

    class _FakeRawReqAdapter:
        def __init__(self, raw):
            self.body = "same"
            self.headers = h_cur
            self.url = "http://u"

    monkeypatch.setattr(
        "stoobly_agent.app.models.adapters.raw_http_request_adapter.RawHttpRequestAdapter",
        _FakeRawReqAdapter,
    )

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        any_diffs = print_request_diff(snapshot, current, full=True)
    finally:
        sys.stdout = old
    out = buf.getvalue()

    assert any_diffs is True
    assert "~ Request headers" in out


def test_response_headers_diff_printed_when_full(monkeypatch):
    h_snap = {"X-Old": "1"}
    h_cur = {"X-New": "2"}
    snapshot = _StubSnapshot(
        py_req=_StubPythonRequest(url="http://u", data="same", headers={"H": "v"}),
        py_res=_StubPythonResponse(content=b"same", headers=h_snap),
    )
    current = _StubCurrentReq(
        url="http://u",
        body="same",
        headers={"H": "v"},
        res_content=b"same",
        res_headers=h_cur,
    )
    current.raw = b"X"

    from stoobly_agent.app.models.adapters.orm import OrmResponseAdapterFactory

    class _FakeRespAdapter:
        def __init__(self, *_args, **_kwargs):
            pass

        def python_response(self):
            return _StubPythonResponse(content=b"same", headers=h_cur)

    monkeypatch.setattr(
        "stoobly_agent.app.models.adapters.orm.OrmResponseAdapterFactory",
        _FakeRespAdapter,
    )

    class _FakeRawReqAdapter:
        def __init__(self, raw):
            self.body = "same"
            self.headers = {"H": "v"}
            self.url = "http://u"

    monkeypatch.setattr(
        "stoobly_agent.app.models.adapters.raw_http_request_adapter.RawHttpRequestAdapter",
        _FakeRawReqAdapter,
    )

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        any_diffs = print_request_diff(snapshot, current, full=True)
    finally:
        sys.stdout = old
    out = buf.getvalue()

    assert any_diffs is True
    assert "~ Response headers" in out


def test_status_code_diff_printed_when_full(monkeypatch):
    snapshot = _StubSnapshot(
        py_req=_StubPythonRequest(url="http://u", data="same", headers={"H": "v"}),
        py_res=_StubPythonResponse(content=b"same", headers={"H": "v"}),
    )
    # Override stub response status via a real-ish object with status_code
    snap_res = _StubPythonResponse(content=b"same", headers={"H": "v"})
    snap_res.status_code = 200
    snapshot._py_res = snap_res

    current = _StubCurrentReq(
        url="http://u",
        body="same",
        headers={"H": "v"},
        res_content=b"same",
        res_headers={"H": "v"},
    )
    current.raw = b"X"

    cur_res = _StubPythonResponse(content=b"same", headers={"H": "v"})
    cur_res.status_code = 502

    class _FakeRespAdapter:
        def __init__(self, *_args, **_kwargs):
            pass

        def python_response(self):
            return cur_res

    monkeypatch.setattr(
        "stoobly_agent.app.models.adapters.orm.OrmResponseAdapterFactory",
        _FakeRespAdapter,
    )

    class _FakeRawReqAdapter:
        def __init__(self, raw):
            self.body = "same"
            self.headers = {"H": "v"}
            self.url = "http://u"

    monkeypatch.setattr(
        "stoobly_agent.app.models.adapters.raw_http_request_adapter.RawHttpRequestAdapter",
        _FakeRawReqAdapter,
    )

    analysis = analyze_request_diff(snapshot, current)
    assert analysis is not None
    assert analysis.status_code_has_diff is True
    assert analysis.snapshot_status_code == "200"
    assert analysis.current_status_code == "502"

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        any_diffs = print_request_diff(snapshot, current, full=True)
    finally:
        sys.stdout = old
    out = buf.getvalue()

    assert any_diffs is True
    assert "~ Status code" not in out
    request_line = _strip_ansi(out.splitlines()[0])
    assert "200" in request_line
    assert "502" in request_line


def test_error_status_response_body_diff_not_skipped(monkeypatch):
    """requests.Response is falsy for status >= 400; body diffs must still compare."""
    import requests

    snap_res = requests.Response()
    snap_res.status_code = 502
    snap_res._content = b"Bad Gateway"

    cur_res = requests.Response()
    cur_res.status_code = 502
    cur_res._content = b"nope"

    assert bool(snap_res) is False
    assert bool(cur_res) is False

    snapshot = _StubSnapshot(
        py_req=_StubPythonRequest(url="http://u", data=b"", headers={}),
        py_res=snap_res,
    )
    current = _StubCurrentReq(url="http://u", body=b"", headers={})
    current.raw = b"X"

    class _FakeRespAdapter:
        def __init__(self, *_args, **_kwargs):
            pass

        def python_response(self):
            return cur_res

    monkeypatch.setattr(
        "stoobly_agent.app.models.adapters.orm.OrmResponseAdapterFactory",
        _FakeRespAdapter,
    )

    class _FakeRawReqAdapter:
        def __init__(self, raw):
            self.body = b""
            self.headers = {}
            self.url = "http://u"

    monkeypatch.setattr(
        "stoobly_agent.app.models.adapters.raw_http_request_adapter.RawHttpRequestAdapter",
        _FakeRawReqAdapter,
    )

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        any_diffs = print_request_diff(snapshot, current, full=True)
    finally:
        sys.stdout = old
    out = buf.getvalue()

    assert any_diffs is True
    assert "~ Response body" in out
    assert "Bad Gateway" in out
    assert "nope" in out


def test_snapshot_yaml_additions_are_green_deletions_are_red():
    """Content only in the snapshot (YAML addition) is green; only in DB is red."""
    from stoobly_agent.app.proxy.test.helpers.diff_service import endgreen, endred, green, red

    analysis = RequestDiffAnalysis(
        request_key_str="key",
        url_line="http://u",
        snapshot_path="/tmp/snap",
        snapshot_method="GET",
        current_method="GET",
        snapshot_status_code="200",
        current_status_code="200",
        snapshot_req_body="shared\nadded-in-yaml\n",
        current_req_body="shared\nonly-in-db\n",
        snapshot_res_body=None,
        current_res_body=None,
        snapshot_req_headers_str=None,
        current_req_headers_str=None,
        snapshot_res_headers_str=None,
        current_res_headers_str=None,
        method_has_diff=False,
        status_code_has_diff=False,
        request_headers_has_diff=False,
        response_headers_has_diff=False,
        request_body_has_diff=True,
        response_body_has_diff=False,
        has_diff=True,
    )

    lines = []
    emit_request_diff(analysis, full=True, emit=lines.append)
    body = "\n".join(lines)
    assert f"{green}added-in-yaml{endgreen}" in body
    assert f"{red}only-in-db{endred}" in body
    # Not reversed.
    assert f"{red}added-in-yaml{endred}" not in body
    assert f"{green}only-in-db{endgreen}" not in body


def test_emit_labeled_diff_strips_trailing_space_on_label_and_body_newline():
    lines = []
    emit_labeled_diff("~ Request body ", "old\nnew\n", emit=lines.append)
    assert lines == ["", "~ Request body", "old\nnew"]


def test_request_sections_have_no_label_trailing_space_or_final_blank():
    """Bodies that already end with \\n must not create a trailing blank after the last section."""
    analysis = RequestDiffAnalysis(
        request_key_str="key",
        url_line="http://u",
        snapshot_path="/tmp/snap",
        snapshot_method="GET",
        current_method="GET",
        snapshot_status_code="200",
        current_status_code="200",
        snapshot_req_body="old\n",
        current_req_body="new\n",
        snapshot_res_body="oldres\n",
        current_res_body="newres\n",
        snapshot_req_headers_str="A: 1",
        current_req_headers_str="A: 2",
        snapshot_res_headers_str=None,
        current_res_headers_str=None,
        method_has_diff=False,
        status_code_has_diff=False,
        request_headers_has_diff=True,
        response_headers_has_diff=False,
        request_body_has_diff=True,
        response_body_has_diff=True,
        has_diff=True,
    )

    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        emit_request_diff(analysis, full=True, emit=print)
    finally:
        sys.stdout = old
    out = buf.getvalue()

    for line in out.splitlines():
        if line.startswith("~ "):
            assert not line.endswith(" "), repr(line)
    # Single blank between sections — not a doubled blank from body\\n + print.
    assert "\n\n\n~ " not in out
    assert out.endswith("\n")
    assert not out.endswith("\n\n")
