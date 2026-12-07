"""Schema checks. Static checks always run; PostgreSQL checks need MAILFLOW_TEST_PSQL
(a libpq connection string for an EMPTY, disposable database) and the psql client."""

import ast
import dataclasses
import json
import os
import re
import subprocess

import pytest

from mailflow.core.adapters import FixtureAdapter
from mailflow.core.config import ROOT
from mailflow.core.models import TABLES, UNIQUE, AuditEvent

SQL = (ROOT / "migrations/versions/0001_initial.sql").read_text()


def sql_columns(table):
    body = re.search(rf"CREATE TABLE {table} \((.*?)\n\);", SQL, re.S)[1]
    return [
        line.split()[0]
        for line in body.strip().splitlines()
        if not line.strip().startswith("CHECK")
    ]


def orm_columns():
    tree = ast.parse((ROOT / "mailflow/db/models.py").read_text())
    return {
        node.name: [s.target.id for s in node.body if isinstance(s, ast.AnnAssign)]
        for node in tree.body
        if isinstance(node, ast.ClassDef)
    }


@pytest.mark.parametrize("cls", list(TABLES))
def test_dataclass_orm_and_sql_agree(cls):
    fields = [f.name for f in dataclasses.fields(cls)]
    assert sql_columns(TABLES[cls]) == fields
    assert orm_columns()[f"{cls.__name__}Row"] == fields
    for column in UNIQUE.get(cls, ()):
        assert re.search(rf"CREATE TABLE {TABLES[cls]} \(.*?\n    {column} [^\n]*UNIQUE", SQL, re.S)


def psql(statement, expect_ok=True):
    run = subprocess.run(
        ["psql", os.environ["MAILFLOW_TEST_PSQL"], "-v", "ON_ERROR_STOP=1", "-qtA"],
        input=statement,
        capture_output=True,
        text=True,
    )
    assert (run.returncode == 0) is expect_ok, run.stderr
    return run.stdout.strip() if expect_ok else run.stderr


def insert(obj):
    payload = json.dumps(dataclasses.asdict(obj), default=lambda v: v.isoformat())
    table = TABLES[type(obj)]
    return (
        f"INSERT INTO {table} SELECT * FROM json_populate_record(NULL::{table}, $j${payload}$j$);"
    )


@pytest.mark.skipif(not os.environ.get("MAILFLOW_TEST_PSQL"), reason="MAILFLOW_TEST_PSQL not set")
def test_migration_accepts_engine_data_and_enforces_constraints(service, samples, reviewer):
    service.ingest_from(FixtureAdapter(samples))
    draft = service.list_drafts(reviewer)[0]
    service.approve_draft(draft.id, draft.version, reviewer)
    service.send_draft(draft.id, reviewer)
    psql("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    psql(SQL.replace("--;;", ""))
    rows = {cls: service.repo.find(cls) for cls in TABLES}
    psql("\n".join(insert(r) for cls in TABLES for r in rows[cls]))
    for cls, table in TABLES.items():
        assert int(psql(f"SELECT count(*) FROM {table};")) == len(rows[cls])
    for cls in UNIQUE:
        if rows[cls]:
            copy = dataclasses.replace(rows[cls][0], id="copy")
            assert "duplicate key" in psql(insert(copy), expect_ok=False)
    event = rows[AuditEvent][0]
    for statement in ("UPDATE audit_events SET actor='x'", "DELETE FROM audit_events"):
        assert "append-only" in psql(f"{statement} WHERE id='{event.id}';", expect_ok=False)
    unapproved = "UPDATE drafts SET status='sent', approved_by='' WHERE status='pending_approval';"
    assert "check constraint" in psql(unapproved, expect_ok=False)
