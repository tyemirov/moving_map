"""Local start and stop commands reach Docker Compose with the expected arguments."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[3]


@pytest.fixture
def checkout(tmp_path):
    """Copy the local commands into a checkout that has no environment file."""
    root = tmp_path / "checkout"
    (root / "images").mkdir(parents=True)
    shutil.copy(REPOSITORY / "Makefile", root)
    for script in ("compose.sh", "start.sh", "stop.sh"):
        shutil.copy(REPOSITORY / "images" / script, root / "images")
    environment = root / ".venv" / "bin"
    environment.mkdir(parents=True)
    # Make installs nothing when this marker is newer than the requirements.
    (root / "requirements.txt").touch()
    (root / "tests" / "unit").mkdir(parents=True)
    (root / "tests" / "unit" / "requirements.txt").touch()
    (root / ".venv" / ".installed").touch()
    return root


@pytest.fixture
def run_make(checkout, tmp_path):
    """Run a Make target with recorded stand-ins for docker, python, and fwd."""
    programs = tmp_path / "programs"
    programs.mkdir()
    calls = tmp_path / "docker-calls"
    docker = programs / "docker"
    docker.write_text(f'#!/bin/sh\necho "$PWD|$*" >> "{calls}"\nexit "${{DOCKER_STATUS:-0}}"\n')
    python = checkout / ".venv" / "bin" / "python"
    python.write_text(f'#!/bin/sh\necho "$PWD|python $*" >> "{calls}"\nexit "${{PREPARE_STATUS:-0}}"\n')
    fwd = programs / "fwd"
    fwd.write_text(f'#!/bin/sh\necho "fwd $*" >> "{calls}"\n')
    for program in (docker, python, fwd):
        program.chmod(0o755)

    def run(target, *options, docker_status=0, prepare_status=0):
        inherited = {name: value for name, value in os.environ.items() if not name.startswith("MOVING_MAP_")}
        result = subprocess.run(
            ["make", *options, target], cwd=checkout, capture_output=True, text=True,
            env={**inherited, "PATH": f"{programs}:{os.environ['PATH']}", "MOVING_MAP_PROJECT": "map-test",
                 "DOCKER_STATUS": str(docker_status), "PREPARE_STATUS": str(prepare_status)},
        )
        return result.returncode, calls.read_text().splitlines() if calls.exists() else []

    return run


def test_down_stops_only_the_project_without_an_environment_file(run_make):
    status, calls = run_make("down")
    assert status == 0
    assert calls == ["/|compose --project-name map-test stop"]


def test_down_ignores_a_compose_file_from_the_shell(run_make, tmp_path, monkeypatch):
    seen = tmp_path / "compose-file"
    docker = tmp_path / "programs" / "docker"
    docker.write_text(docker.read_text().replace("exit ", f'echo "${{COMPOSE_FILE-unset}}" > "{seen}"\nexit '))
    monkeypatch.setenv("COMPOSE_FILE", "docker-compose.yml")
    status, _ = run_make("down")
    assert status == 0
    assert seen.read_text() == "unset\n"


@pytest.mark.parametrize("target", ["up", "down", "deploy"])
def test_a_dry_run_starts_and_stops_nothing(run_make, target):
    assert run_make(target, "--dry-run") == (0, [])


def test_up_prepares_the_database_before_the_other_services_start(run_make):
    status, calls = run_make("up")
    database, preparation, services = calls
    assert status == 0
    assert "--project-name map-test" in database
    assert database.endswith("up -d --build --wait timescale")
    assert preparation.endswith("python data/refresh.py prepare")
    assert services.endswith("up -d --build --wait")


def test_up_starts_the_other_services_when_the_preparation_fails(run_make):
    status, calls = run_make("up", prepare_status=1)
    assert status != 0
    assert calls[-1].endswith("up -d --build --wait")


def test_up_starts_the_other_services_without_a_python_environment(run_make, checkout, monkeypatch):
    (checkout / ".venv" / ".installed").unlink()
    monkeypatch.setenv("PYTHON", "false")
    status, calls = run_make("up")
    assert status != 0
    assert calls[-1].endswith("up -d --build --wait")
    assert not any("refresh.py" in call for call in calls)


def test_up_starts_the_other_services_when_the_database_fails(run_make):
    status, calls = run_make("up", docker_status=1)
    assert status != 0
    assert calls[-1].endswith("up -d --build --wait")
    assert not any("refresh.py" in call for call in calls)


@pytest.mark.parametrize("target", ["up", "down"])
def test_a_docker_failure_fails_the_command(run_make, target):
    status, _ = run_make(target, docker_status=1)
    assert status != 0


def test_deploy_delegates_the_complete_delivery_to_fwd(run_make, checkout):
    assert run_make("deploy") == (0, [f"fwd deploy --app-root {checkout}"])


def test_deploy_uses_the_selected_fwd(run_make):
    status, calls = run_make("deploy", "FWD_EXECUTABLE=false")
    assert status != 0
    assert calls == []
