"""Benchmark InterceptedRequestsLogger, the writer behind `request log`.

Times the logger alone, not full proxy traffic. Numbers depend on the machine, so
there are no pass/fail limits: compare two checkouts on the same machine.

  make bench/request-log

To measure another checkout with this script, point PYTHONPATH at it:

  PYTHONPATH=/path/to/other/checkout poetry run python benchmarks/request_log.py
"""
import argparse
import os
import shutil
import statistics
import sys
import tempfile
import threading
import time

# (name, threads, calls per thread, pause between calls in seconds, project key header)
CASES = [
  ('1 thread', 1, 3000, 0, False),
  ('8 threads non-stop', 8, 800, 0, False),
  ('32 threads non-stop', 32, 200, 0, False),
  ('32 threads, 50ms pause', 32, 60, 0.05, False),
  # A request that overrides the project takes a second settings lookup.
  ('1 thread, project header', 1, 3000, 0, True),
]
SETTINGS_COMMITS = 100


def parse_args() -> argparse.Namespace:
  """Parse command line options."""
  parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
  parser.add_argument('--runs', type=int, default=3, help='runs per case, the median is reported')
  parser.add_argument('--scale', type=float, default=1.0, help='multiplier for the number of log calls')
  args = parser.parse_args()
  if args.runs < 1 or args.scale <= 0:
    parser.error('--runs and --scale must be positive')
  return args


def measure(log, flush, threads: int, calls: int, pause: float) -> tuple:
  """Call log() from several threads at once.

  Args:
      log: Function that logs one entry.
      flush: Function that blocks until logged entries are written.
      threads: Number of threads.
      calls: Calls made by each thread.
      pause: Seconds each thread sleeps between calls.

  Returns:
      p50 and p99 seconds per call, calls per second, and entries written per
      second. Writing happens on another thread, so only the last one includes it.

  Raises:
      RuntimeError: If a call raised in any thread.
  """
  latencies = []
  errors = []

  def work() -> None:
    try:
      for _ in range(calls):
        start = time.perf_counter()
        log()
        latencies.append(time.perf_counter() - start)
        if pause:
          time.sleep(pause)
    except Exception as e:
      errors.append(e)

  workers = [threading.Thread(target=work) for _ in range(threads)]
  start = time.perf_counter()
  for worker in workers:
    worker.start()
  for worker in workers:
    worker.join()
  elapsed = time.perf_counter() - start
  flush()
  drained = time.perf_counter() - start

  if errors:
    raise RuntimeError(f"{len(errors)} threads failed, first error: {errors[0]!r}")

  latencies.sort()
  count = len(latencies)
  return latencies[count // 2], latencies[int(count * 0.99)], count / elapsed, count / drained


def count_lines(path: str) -> int:
  """Return the number of lines in a file."""
  with open(path, encoding='utf-8') as f:
    return sum(1 for _ in f)


def run(args: argparse.Namespace, work_dir: str) -> None:
  """Run every case and print the results."""
  # Imported here because these read HOME and the current directory on import.
  import stoobly_agent
  from mitmproxy.test import tflow
  from stoobly_agent.app.settings import Settings
  from stoobly_agent.config.constants import custom_headers
  from stoobly_agent.lib.api.keys.project_key import ProjectKey
  from stoobly_agent.lib.intercepted_requests.logger import InterceptedRequestsLogger
  from stoobly_agent.lib.intercepted_requests.simple_logger import SimpleInterceptedRequestsLogger

  log_path = os.path.join(work_dir, 'requests.json')
  InterceptedRequestsLogger.set_file_path(log_path)
  SimpleInterceptedRequestsLogger.enable_logger_file()

  flow = tflow.tflow(resp=True)
  project_flow = tflow.tflow(resp=True)
  project_flow.request.headers[custom_headers.PROJECT_KEY] = ProjectKey.encode(5, 1)

  def log_call(f):
    return lambda: InterceptedRequestsLogger.info('benchmark', request=f.request, response=f.response)

  print(f"measuring {os.path.dirname(stoobly_agent.__file__)}")
  print(f"{'case':26}{'p50':>10}{'p99':>10}{'calls/s':>10}{'written/s':>11}")

  flush = InterceptedRequestsLogger.flush
  measure(log_call(flow), flush, 1, 300, 0)  # warm up
  for name, threads, calls, pause, has_project_header in CASES:
    log = log_call(project_flow if has_project_header else flow)
    calls = max(1, int(calls * args.scale))
    results = []
    for _ in range(args.runs):
      before = count_lines(log_path)
      results.append(measure(log, flush, threads, calls, pause))
      # Guard against timing a logger that is silently dropping entries.
      written = count_lines(log_path) - before
      if written < threads * calls:
        raise RuntimeError(f"{name}: expected {threads * calls} entries, found {written}")
    p50, p99, rate, written_rate = (statistics.median(values) for values in zip(*results))
    print(f"{name:26}{p50 * 1e6:>8.0f}us{p99 * 1e6:>8.0f}us{rate:>10.0f}{written_rate:>11.0f}")

  settings = Settings.instance(os.path.join(work_dir, 'settings'))
  settings.commit()
  durations = []
  for _ in range(SETTINGS_COMMITS):
    start = time.perf_counter()
    settings.commit()
    durations.append(time.perf_counter() - start)
  print(f"Settings.commit() median: {statistics.median(durations) * 1e3:.2f}ms")

  InterceptedRequestsLogger.shutdown()


def main() -> None:
  """Run the benchmark in a temporary directory so real data is never touched."""
  args = parse_args()

  for name in list(os.environ):
    if name.startswith('STOOBLY_'):
      del os.environ[name]

  cwd = os.getcwd()
  work_dir = tempfile.mkdtemp(prefix='stoobly-bench-')
  os.environ['HOME'] = work_dir
  os.chdir(work_dir)
  try:
    run(args, work_dir)
  finally:
    os.chdir(cwd)
    shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == '__main__':
  sys.exit(main())
