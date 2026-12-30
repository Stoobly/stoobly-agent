import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[4]


def test_request_log_benchmark_runs():
  """Keep the benchmark working as the logger changes. Timings are not asserted."""
  result = subprocess.run(
    [sys.executable, str(ROOT / 'benchmarks' / 'request_log.py'), '--runs', '1', '--scale', '0.02'],
    capture_output=True,
    cwd=ROOT,
    text=True,
    timeout=120,
  )

  assert result.returncode == 0, result.stderr
  assert '32 threads non-stop' in result.stdout
  assert 'Settings.commit() median' in result.stdout
