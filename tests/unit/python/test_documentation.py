"""The README names only commands and settings that exist."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[3]
README = (REPOSITORY / "README.md").read_text()
SETTING = re.compile(r"\b(?:MOVING_MAP|POSTGRES|NOMINATIM)_[A-Z_]+\b")


@pytest.mark.parametrize("target", sorted(set(re.findall(r"\bmake ([a-z][a-z-]+)", README))))
def test_each_documented_make_target_exists(target):
    # Read the file only. Make can run a recipe even in a dry run.
    assert re.search(rf"^{target}:", (REPOSITORY / "Makefile").read_text(), flags=re.MULTILINE)


@pytest.mark.parametrize("command", sorted(set(re.findall(r"data/refresh\.py ([a-z-]+)", README))))
def test_each_documented_data_command_exists(command):
    subprocess.run(
        [sys.executable, str(REPOSITORY / "data" / "refresh.py"), command, "--help"], check=True, capture_output=True,
    )


def test_the_documented_settings_are_the_settings_of_the_stack():
    sources = [*REPOSITORY.glob("images/*.yml"), REPOSITORY / "images" / "compose.sh"]
    used = {name for source in sources for name in re.findall(r"\$\{([A-Z_]+)", source.read_text())}
    assert set(SETTING.findall(README)) == {name for name in used if SETTING.fullmatch(name)}


def test_no_tracked_file_names_a_machine():
    names = "|".join(("computer" + "cat", "/home/" + r"\w+", r"\.la" + "n\\b"))
    result = subprocess.run(
        ["git", "grep", "-nIE", names, "--", "README.md", "Makefile", "data", "frontend", "images", "tests"],
        cwd=REPOSITORY, capture_output=True, text=True,
    )
    # Git returns 1 when it finds nothing, and a higher number when the search fails.
    assert (result.returncode, result.stdout) == (1, "")
