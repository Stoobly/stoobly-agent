import errno
import os
import signal
import socket
import subprocess
import sys
import time

import pytest

from stoobly_agent.config.constants.env_vars import AGENT_CONTEXT_DIR, CONTEXT_DIR, ENV

HOST = '127.0.0.1'
TIMEOUT = 30

def free_port() -> int:
  with socket.socket() as sock:
    sock.bind((HOST, 0))
    return sock.getsockname()[1]

def start_run(cwd, *args: str) -> subprocess.Popen:
  """Start `stoobly-agent run` in a subprocess isolated from the real home directory.

  Args:
    cwd: Directory used as both the working and home directory.
    *args: Options passed to the run command.

  Returns:
    The started process.
  """
  env = {k: v for k, v in os.environ.items() if k not in (AGENT_CONTEXT_DIR, CONTEXT_DIR, ENV)}
  env['HOME'] = str(cwd)

  with open(cwd / 'run.log', 'w') as output:
    return subprocess.Popen(
      [sys.executable, '-m', 'stoobly_agent', 'run', '--ui-host', HOST, *args],
      cwd=cwd,
      env=env,
      stdout=output,
      stderr=subprocess.STDOUT,
      # Ctrl-C must not be ignored even if the test runner itself ignores it
      preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )

def wait_for_port(process: subprocess.Popen, port: int):
  deadline = time.time() + TIMEOUT
  while time.time() < deadline:
    assert process.poll() is None, 'run exited before the UI started'
    try:
      socket.create_connection((HOST, port), 1).close()
      return
    except OSError:
      time.sleep(0.1)
  pytest.fail('UI did not start')

def stop(process: subprocess.Popen):
  if process.poll() is None:
    process.kill()
    process.wait()

@pytest.mark.skipif(sys.platform == 'win32', reason='uses POSIX signals')
class TestRunExit:
  def test_exits_when_proxy_fails_to_bind(self, tmp_path):
    with socket.socket() as holder:
      holder.bind((HOST, 0))
      holder.listen()

      process = start_run(
        tmp_path,
        '--ui-port', str(free_port()),
        '--proxy-host', HOST,
        '--proxy-port', str(holder.getsockname()[1]),
      )
      try:
        assert process.wait(timeout=TIMEOUT) == 1
      finally:
        stop(process)

      assert 'address already in use' in (tmp_path / 'run.log').read_text()

  def test_exits_when_ui_fails_to_bind_with_proxy(self, tmp_path) -> None:
    """A busy UI port must fail before the proxy starts."""
    with socket.socket() as holder:
      holder.bind((HOST, 0))
      holder.listen()

      ui_port = holder.getsockname()[1]
      process = start_run(
        tmp_path,
        '--ui-port', str(ui_port),
        '--proxy-host', HOST,
        '--proxy-port', str(free_port()),
      )
      try:
        assert process.wait(timeout=TIMEOUT) == 1
      finally:
        stop(process)

      output = (tmp_path / 'run.log').read_text()
      assert os.strerror(errno.EADDRINUSE) in output
      assert f'UI failed to listen on {HOST}:{ui_port}' in output
      assert '--ui-port' in output
      assert 'Error logged during startup, exiting...' in output.splitlines()
      assert 'Traceback' not in output
      assert 'Proxy starting' not in output

  def test_proxyless_exits_when_ui_fails_to_bind(self, tmp_path) -> None:
    """A busy UI port must fail the command even when no proxy is running."""
    with socket.socket() as holder:
      holder.bind((HOST, 0))
      holder.listen()

      ui_port = holder.getsockname()[1]
      process = start_run(
        tmp_path, '--proxyless', '--ui-port', str(ui_port),
      )
      try:
        assert process.wait(timeout=TIMEOUT) == 1
      finally:
        stop(process)

      output = (tmp_path / 'run.log').read_text()
      assert os.strerror(errno.EADDRINUSE) in output
      assert f'UI failed to listen on {HOST}:{ui_port}' in output
      assert '--ui-port' in output
      assert 'Error logged during startup, exiting...' in output.splitlines()
      assert 'Traceback' not in output

  def test_proxyless_suggests_ui_host_when_host_cannot_be_resolved(self, tmp_path) -> None:
    """An unresolvable UI host must suggest --ui-host, not --ui-port."""
    ui_port = free_port()
    process = start_run(
      tmp_path, '--proxyless', '--ui-host', 'nosuch.invalid',
      '--ui-port', str(ui_port),
    )
    try:
      assert process.wait(timeout=TIMEOUT) == 1
    finally:
      stop(process)

    output = (tmp_path / 'run.log').read_text()
    assert f'UI failed to listen on nosuch.invalid:{ui_port}' in output
    assert 'Choose another UI host with --ui-host.' in output
    assert 'Choose another UI port with --ui-port.' not in output
    assert 'Error logged during startup, exiting...' in output.splitlines()
    assert 'Traceback' not in output

  def test_proxyless_serves_ui_until_interrupted(self, tmp_path):
    ui_port = free_port()
    process = start_run(tmp_path, '--proxyless', '--ui-port', str(ui_port))
    try:
      wait_for_port(process, ui_port)
      with pytest.raises(subprocess.TimeoutExpired):
        process.wait(timeout=2)

      process.send_signal(signal.SIGINT)

      assert process.wait(timeout=TIMEOUT) == 0
    finally:
      stop(process)
