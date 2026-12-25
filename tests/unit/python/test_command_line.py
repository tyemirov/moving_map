"""The refresh program separates its results from its progress and failure messages."""

import subprocess
import sys

from command_options import DATA


def test_progress_reaches_standard_error_without_library_details():
    program = (
        "import logging, refresh; refresh.configure_logging(); refresh.LOGGER.info('Loading');"
        "logging.getLogger('moving_map.stations').info('Reading');"
        "logging.getLogger('alembic').info('Hidden'); refresh.show_result({'rows': 1})"
    )
    result = subprocess.run([sys.executable, "-c", program], cwd=DATA, capture_output=True, text=True, check=True)
    assert result.stderr == "Loading\nReading\n"
    assert result.stdout == '{\n  "rows": 1\n}\n'


def test_a_failure_reaches_standard_error_and_the_exit_status(tmp_path):
    result = subprocess.run(
        [sys.executable, str(DATA / "refresh.py"), "sales-tax", "--directory", str(tmp_path)],
        capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == f"refresh.py failed: No tax CSV files found in {tmp_path}\n"
