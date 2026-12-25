"""The integration suite starts only the services and checks that the caller selects."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[3]
SUITE = REPOSITORY / "tests" / "smoke" / "run.sh"
# A failure here ends the map test before it waits for the geocoder.
MAP_FIXTURE = str(SUITE.parent / "map_fixture.py")
PROGRAMS = ("docker", "npm", "npx", "node", "python")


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
        )
        program.chmod(0o755)

    def run(*names, failing_command="none"):
        result = subprocess.run(
            ["bash", str(SUITE), *names], capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env={**os.environ, "PATH": f"{programs}:{os.environ['PATH']}", "TMPDIR": str(tmp_path),
                 "FAILING_COMMAND": failing_command, "INTEGRATION_PYTHON": str(programs / "python")},
        )
        return result, calls.read_text().splitlines()

    return run


def test_the_complete_suite_runs_without_a_name(run_suite):
    result, _ = run_suite(failing_command="compose")
    assert "Integration tests: imports refresh migrations startup deployment map\n" in result.stdout


@pytest.mark.parametrize("arguments", [[], ["TESTS=refresh"]])
def test_full_ci_ignores_a_selection(monkeypatch, arguments):
    monkeypatch.setenv("TESTS", "refresh")
    planned = subprocess.run(
        ["make", "--dry-run", "ci", *arguments], cwd=REPOSITORY, capture_output=True, text=True, check=True,
    ).stdout
    assert [line.split() for line in planned.splitlines() if "run.sh" in line] == [["bash", "tests/smoke/run.sh"]]


def python_calls(calls):
    return [call.split()[1:] for call in calls if call.startswith("python ")]


def test_the_map_test_prepares_the_database_and_loads_the_map_fixture(run_suite):
    _, calls = run_suite("map", failing_command=MAP_FIXTURE)
    prepared, loaded = python_calls(calls)
    assert prepared == [str(REPOSITORY / "data" / "refresh.py"), "prepare"]
    assert loaded[0] == MAP_FIXTURE


def service_calls(calls, operation):
    """Return the arguments that follow a Docker Compose operation."""
    return [call.split(f" {operation}", 1)[1].split() for call in calls if f" {operation}" in call]


def test_an_unknown_name_stops_the_suite_before_any_work(run_suite):
    result, calls = run_suite("refresh", "unknown")
    assert result.returncode == 2
    assert "Unknown integration test: unknown" in result.stderr
    assert "imports refresh migrations startup deployment map" in result.stderr
    assert calls == []


@pytest.mark.parametrize("name", ["imports", "refresh", "migrations"])
def test_a_database_test_starts_only_the_database(run_suite, name):
    _, calls = run_suite(name)
    (test_run,) = python_calls(calls)
    assert test_run[-1] == str(SUITE.parent / f"test_{name}.py")
    assert service_calls(calls, "build") == [["timescale"]]
    assert [arguments[-1] for arguments in service_calls(calls, "up -d")] == ["timescale"]
    assert not any(call.startswith(("npm ", "npx ")) for call in calls)


def test_the_startup_test_follows_the_other_database_tests(run_suite):
    _, calls = run_suite("startup", "refresh")
    assert [call[-1] for call in python_calls(calls)] == [
        str(SUITE.parent / "test_refresh.py"), str(SUITE.parent / "test_startup.py"),
    ]
    assert service_calls(calls, "build") == [["timescale", "pg_tileserv"]]
    assert not any(call.startswith(("npm ", "npx ")) for call in calls)


def test_the_deployment_test_starts_nothing_else(run_suite):
    _, calls = run_suite("deployment")
    assert [call[-1] for call in python_calls(calls)] == [str(SUITE.parent / "test_deployment.py")]
    assert service_calls(calls, "build") == service_calls(calls, "up -d") == []


def test_the_deployment_test_runs_beside_the_other_tests(run_suite):
    _, calls = run_suite("deployment", "refresh")
    assert [call[-1] for call in python_calls(calls)] == [
        str(SUITE.parent / "test_deployment.py"), str(SUITE.parent / "test_refresh.py"),
    ]


@pytest.mark.parametrize("names", [(), ("map",), ("refresh", "map")])
def test_the_map_test_prepares_the_browser(run_suite, names):
    result, calls = run_suite(*names, failing_command="compose")
    assert result.returncode != 0
    assert any(call.startswith("npm ci") for call in calls)
    assert any("playwright install" in call for call in calls)


def test_the_geocoder_starts_after_the_startup_test(run_suite):
    _, calls = run_suite("map", "startup", failing_command=MAP_FIXTURE)
    assert service_calls(calls, "build")[-1] == []
    startup_test = next(number for number, call in enumerate(calls) if call.endswith("test_startup.py"))
    assert [arguments[-1] for arguments in service_calls(calls[:startup_test], "up -d")] == ["timescale"]
    assert [arguments[-1] for arguments in service_calls(calls[startup_test:], "up -d")] == ["nominatim"]


def test_the_integration_tests_refuse_another_project(monkeypatch):
    monkeypatch.delenv("MOVING_MAP_PROJECT", raising=False)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-c", str(SUITE.parent / "pytest.ini"), str(SUITE.parent / "test_startup.py")],
        capture_output=True, text=True,
    )
    assert result.returncode == 2
    assert "make test-integration TESTS=<names>" in result.stdout + result.stderr


def test_every_run_removes_its_own_containers(run_suite):
    result, calls = run_suite("refresh", failing_command="build")
    assert result.returncode != 0
    assert "down --volumes" in calls[-1]
