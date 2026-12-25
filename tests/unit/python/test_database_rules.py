"""Repository code reaches databases only through the ORM."""

import ast
import re
import subprocess
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[3]
RAW_SQL_CALLS = {"text", "literal_column", "DDL", "exec_driver_sql", "TextClause"}
RAW_SQL_MODULES = {"sqlite3", "psycopg"}
STATEMENT = re.compile(
    r"\b(SELECT\s.+\sFROM|SELECT\s+\w+\(|INSERT\s+INTO|UPDATE\s+\S+\s+SET|DELETE\s+FROM|TRUNCATE\s+\w|"
    r"(CREATE|DROP|ALTER)\s+(OR\s+REPLACE\s+)?(TEMP\w*\s+|MATERIALIZED\s+|UNIQUE\s+)?"
    r"(TABLE|VIEW|INDEX|SCHEMA|FUNCTION|EXTENSION|DATABASE|TYPE|SEQUENCE)|COPY\s+\S+\s+(FROM|TO)\s)",
    re.DOTALL,
)
SHELL_CLIENT = re.compile(r"\b(psql|pg_restore|sqlite3)\b")


def tracked_files(*patterns):
    listing = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "--", *patterns],
        cwd=REPOSITORY, capture_output=True, text=True, check=True,
    ).stdout.split("\n")
    files = [REPOSITORY / name for name in listing if name]
    return [path for path in files if path.is_file() and path != Path(__file__).resolve()]


def called_name(call):
    return call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", None)


def python_problems(source):
    """List the raw SQL in one Python file."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            modules = {alias.name for alias in node.names} | {getattr(node, "module", None)}
            if modules & (RAW_SQL_MODULES | RAW_SQL_CALLS):
                yield f"line {node.lineno} imports raw database access"
        elif isinstance(node, ast.Call):
            first = node.args[0] if node.args else None
            if called_name(node) in RAW_SQL_CALLS:
                yield f"line {node.lineno} calls {called_name(node)}"
            elif called_name(node) == "execute" and isinstance(first, (ast.Constant, ast.JoinedStr)):
                yield f"line {node.lineno} executes a string"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and STATEMENT.search(node.value):
            yield f"line {node.lineno} contains SQL text"


@pytest.mark.parametrize(
    "source",
    [
        "import sqlite3",
        "from sqlalchemy import text",
        "sqlalchemy.text(statement)",
        "op.execute(f'{statement}')",
        "connection.exec_driver_sql(statement)",
        "query = 'SELECT name FROM us_states'",
        "query = 'CREATE TEMP TABLE staged (id integer)'",
    ],
)
def test_the_review_finds_raw_sql(source):
    assert list(python_problems(source))


def test_the_review_accepts_orm_code_and_prose():
    assert list(python_problems("session.execute(select(UsState))\nraise ValueError('Select a year from the list')")) == []


def test_python_code_contains_no_sql():
    problems = {
        str(path.relative_to(REPOSITORY)): found
        for path in tracked_files("*.py") if (found := list(python_problems(path.read_text())))
    }
    assert problems == {}


def test_the_repository_has_no_sql_files():
    assert tracked_files("*.sql") == []


def test_scripts_and_commands_use_no_sql_client():
    files = tracked_files("*.sh", "*.yml", "*.yaml", "Makefile", "README.md", "*.cjs", "*.mjs", "*.js")
    assert [str(path.relative_to(REPOSITORY)) for path in files if SHELL_CLIENT.search(path.read_text())] == []
