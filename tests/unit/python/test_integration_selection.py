"""The integration suite starts only the services and checks that the caller selects."""

import os
import subprocess
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[3]
SUITE = REPOSITORY / "tests" / "smoke" / "run.sh"
PROGRAMS = ("docker", "git", "npm", "npx", "node")


@pytest.fixture
def run_suite(tmp_path):
    """Run the suite with recorded stand-ins for containers, downloads, and browsers."""
    programs = tmp_path / "programs"
    programs.mkdir()
    calls = tmp_path / "calls"
    calls.touch()
    for name in PROGRAMS:
        program = programs / name
        program.write_text(
            f'#!/bin/sh\necho "{name} $*" >> "{calls}"\n'
            'case " $* " in *" ${FAILING_COMMAND:-none} "*) exit 1;; esac\n'
            f'case " $* " in *" -f - "*) cat >> "{tmp_path / "loaded.sql"}";; esac\n'
        )
        program.chmod(0o755)

    def run(*names, failing_command="none"):
        result = subprocess.run(
            ["bash", str(SUITE), *names], capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env={**os.environ, "PATH": f"{programs}:{os.environ['PATH']}", "TMPDIR": str(tmp_path),
                 "FAILING_COMMAND": failing_command},
        )
        return result, calls.read_text().splitlines()

    return run


def test_the_complete_suite_runs_without_a_name(run_suite):
    result, _ = run_suite(failing_command="compose")
    assert "Integration tests: imports refresh map\n" in result.stdout


@pytest.mark.parametrize("arguments", [[], ["TESTS=refresh"]])
def test_full_ci_ignores_a_selection(monkeypatch, arguments):
    monkeypatch.setenv("TESTS", "refresh")
    planned = subprocess.run(
        ["make", "--dry-run", "ci", *arguments], cwd=REPOSITORY, capture_output=True, text=True, check=True,
    ).stdout
    assert [line.split() for line in planned.splitlines() if "run.sh" in line] == [["bash", "tests/smoke/run.sh"]]


def test_the_import_test_loads_the_map_fixture(run_suite, tmp_path):
    run_suite("imports")
    assert "CREATE TABLE us_zipcodes" in (tmp_path / "loaded.sql").read_text()


def service_calls(calls, operation):
    """Return the arguments that follow a Docker Compose operation."""
    return [call.split(f" {operation}", 1)[1].split() for call in calls if f" {operation}" in call]


def test_an_unknown_name_stops_the_suite_before_any_work(run_suite):
    result, calls = run_suite("refresh", "unknown")
    assert result.returncode == 2
    assert "Unknown integration test: unknown" in result.stderr
    assert "imports refresh map" in result.stderr
    assert calls == []


@pytest.mark.parametrize(
    ("name", "message", "other_message"),
    [
        ("imports", "Checking valid ZIP data", "Checking the data refresh"),
        ("refresh", "Checking the data refresh", "Checking valid ZIP data"),
    ],
)
def test_a_database_test_starts_only_the_database(run_suite, name, message, other_message):
    result, calls = run_suite(name)
    assert message in result.stdout
    assert other_message not in result.stdout
    assert service_calls(calls, "build") == [["timescale"]]
    assert [arguments[-1] for arguments in service_calls(calls, "up -d")] == ["timescale"]
    assert not any(call.startswith(("git ", "npm ", "npx ")) for call in calls)


@pytest.mark.parametrize("names", [(), ("map",), ("refresh", "map")])
def test_the_map_test_prepares_the_browser(run_suite, names):
    result, calls = run_suite(*names, failing_command="compose")
    assert result.returncode != 0
    assert any(call.startswith("npm ci") for call in calls)
    assert any("playwright install" in call for call in calls)


def test_the_map_test_starts_the_geocoder_with_the_database(run_suite):
    _, calls = run_suite("map")
    assert service_calls(calls, "build")[-1] == []
    assert service_calls(calls, "up -d")[0][-2:] == ["timescale", "nominatim"]


def test_every_run_removes_its_own_containers(run_suite):
    result, calls = run_suite("refresh", failing_command="build")
    assert result.returncode != 0
    assert "down --volumes" in calls[-1]
