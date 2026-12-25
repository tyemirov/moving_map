"""The refresh program separates its results from its progress and failure messages."""

import subprocess
import sys

from command_options import DATA


def test_a_failure_reaches_standard_error_and_the_exit_status(tmp_path):
    result = subprocess.run(
        [sys.executable, str(DATA / "refresh.py"), "sales-tax", "--directory", str(tmp_path)],
        capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == f"refresh.py failed: No tax CSV files found in {tmp_path}\n"
