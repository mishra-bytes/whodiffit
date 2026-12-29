"""Upgrades of the database (docs/ARCHITECTURE.md section 12.1).

There was no change of the tables yet, so most tests here use made-up steps.
"""

import re
import sqlite3
from pathlib import Path

import pytest
from started_case import StartedCase

from whodiffit import db
from whodiffit.cli import app
from whodiffit.db import CannotStart, LocalFiles, RecordLost, open_database
from whodiffit.redact import Hidden
from whodiffit.runner.guard import Blocked

NOWHERE = "http://127.0.0.1:9"
SCHEMAS = Path(__file__).with_name("schemas")
STEPS = {
    1: "ALTER TABLE cases ADD COLUMN note TEXT; UPDATE cases SET note = 'first';",
    # Makes a table again that others point to, which is the only way to change its rules.
    2: """
        CREATE TABLE new_tests AS SELECT * FROM tests;
        DROP TABLE tests;
        ALTER TABLE new_tests RENAME TO tests;
        CREATE UNIQUE INDEX one_test ON tests (id);
        UPDATE cases SET note = note || ' second';
    """,
}


@pytest.fixture
def newer(monkeypatch):
    """This program becomes a later version, with these steps."""

    def become(steps: dict[int, str]) -> None:
        monkeypatch.setattr(db, "UPGRADES", steps)
        monkeypatch.setattr(db, "SCHEMA_NUMBER", 1 + len(steps))

    return become


def tables(connection: sqlite3.Connection) -> list[tuple]:
    return connection.execute("SELECT type, name, sql FROM sqlite_schema ORDER BY name").fetchall()


def dump(file: Path) -> list[str]:
    with sqlite3.connect(file) as connection:
        number = connection.execute("PRAGMA user_version").fetchone()[0]
        lines = [f"number {number}", *connection.iterdump()]
    connection.close()
    return lines


def copies() -> list[Path]:
    return sorted(LocalFiles().folder.glob("before-upgrade-*"))


# --- The real steps


def test_the_tables_of_this_version_are_kept_for_later_tests():
    """If this fails, the tables changed: add a step to UPGRADES and a new file, edit no old one."""
    kept = SCHEMAS / f"{db.SCHEMA_NUMBER}.sql"
    assert kept.read_text() == Path(db.__file__).with_name("schema.sql").read_text()
    assert sorted(db.UPGRADES) == list(range(1, db.SCHEMA_NUMBER))
    numbers = {int(file.stem) for file in SCHEMAS.glob("*.sql")}
    assert numbers == set(range(1, db.SCHEMA_NUMBER + 1))


@pytest.mark.parametrize("number", range(1, db.SCHEMA_NUMBER + 1))
def test_every_earlier_version_becomes_the_same_as_a_new_one(number):
    with open_database() as database:
        new = tables(database._connection)
    own = LocalFiles()
    own.database.unlink()
    db.make_private_file(own.database)
    connection = sqlite3.connect(own.database, autocommit=True)
    connection.executescript((SCHEMAS / f"{number}.sql").read_text())
    connection.execute(f"PRAGMA user_version = {number}")
    connection.close()
    with open_database(tell_of_upgrade=lambda _: None) as database:
        assert list(map(tuple, tables(database._connection))) == list(map(tuple, new))


# --- How an upgrade is done


def test_all_steps_run_once_and_the_old_cases_are_kept(newer):
    with open_database() as database:
        case = database.insert("cases", state="finished", started_at=1.0, finished_at=2.0)
    before = dump(LocalFiles().database)
    newer(STEPS)
    told = []
    for _ in range(2):  # the second time there is nothing to do
        with open_database(tell_of_upgrade=told.append) as database:
            (row,) = database.select("cases")
            assert (row["id"], row["note"].text) == (case, "first second")
            foreign_keys = database._connection.execute("PRAGMA foreign_keys").fetchone()[0]
            assert foreign_keys == 1
    (copy,) = copies()
    assert len(told) == 1 and str(copy) in told[0]
    assert dump(copy) == before
    assert copy.stat().st_mode & 0o777 == 0o600
    assert not list(copy.parent.glob("before-upgrade-*-wal"))


def test_the_copy_has_what_is_not_yet_in_the_main_file(newer):
    """After a crash, the newest rows are only in the file beside the database."""
    with open_database():
        pass
    own = LocalFiles()
    crashed = sqlite3.connect(own.database, autocommit=True)
    crashed.execute("PRAGMA wal_autocheckpoint = 0")
    crashed.execute("INSERT INTO cases (id, state, started_at) VALUES (7, 'finished', 1.0)")
    try:
        assert own.database_parts[1].stat().st_size > 0
        newer(STEPS)
        with open_database(tell_of_upgrade=lambda _: None) as database:
            assert [row["id"] for row in database.select("cases")] == [7]
    finally:
        crashed.close()
    (copy,) = copies()
    assert any(line.startswith('INSERT INTO "cases" VALUES(7,') for line in dump(copy))


@pytest.mark.parametrize(
    "second",
    [
        "UPDATE nothing SET a = 1;",
        "INSERT INTO causes (case_id, change_set_id, suggested_by) VALUES (9, 9, 'search');",
        "UPDATE cases SET note = 'half'; COMMIT;",
    ],
    ids=["a step fails", "a row points to nothing", "a step ends the transaction"],
)
def test_if_a_step_fails_nothing_is_changed(newer, second):
    with open_database() as database:
        database.insert("cases", state="finished", started_at=1.0)
    before = dump(LocalFiles().database)
    newer({1: STEPS[1], 2: second})
    for _ in range(2):
        with pytest.raises(CannotStart, match="unchanged, and nothing was sent"):
            with open_database(tell_of_upgrade=lambda _: None):
                pass
    assert dump(LocalFiles().database) == before
    assert copies() == []  # no pile of copies


def test_a_number_that_never_existed_is_damage_and_not_an_old_version():
    with open_database():
        pass
    connection = sqlite3.connect(LocalFiles().database, autocommit=True)
    connection.execute("PRAGMA user_version = -1")
    connection.close()
    with pytest.raises(RecordLost, match="damaged"):
        with open_database(tell_of_upgrade=lambda _: None):
            pass
    assert copies() == []


def test_without_a_copy_nothing_is_changed(newer, monkeypatch):
    with open_database():
        pass
    before = dump(LocalFiles().database)
    newer(STEPS)

    def full(*_):
        raise OSError("No space left on device")

    monkeypatch.setattr(db, "copy_database", full)
    with pytest.raises(CannotStart, match="OSError"):
        with open_database(tell_of_upgrade=lambda _: None):
            pass
    assert dump(LocalFiles().database) == before


def test_a_blocked_target_is_still_blocked_after_an_upgrade(tmp_path, newer):
    with open_database() as database:
        started = StartedCase(tmp_path / "case", database, NOWHERE)
        (setup,) = database.select("setups", id=started.setup_ids["failing"])
        database.insert(
            "changes",
            test_id=started.new_test(),
            setup_id=setup["id"],
            difference_id=next(iter(started.difference_ids.values())),
            kind="setting",
            target=setup["target"],
            made_by="engine",
            state="attempted",
            undo_steps=Hidden("{}"),
            reserve_requests=1,
            reserve_seconds=1.0,
            updated_at=1.0,
            updated_clock=1.0,
        )
    newer(STEPS)
    with open_database(tell_of_upgrade=lambda _: None) as database:
        with pytest.raises(Blocked):
            StartedCase(tmp_path / "again", database, NOWHERE)
        assert database.select("requests") == []


# --- Which commands do it


def test_only_run_and_restore_upgrade(newer, tmp_path, capsys):
    with open_database() as database:
        database.insert("cases", state="finished", started_at=1.0)
    before = dump(LocalFiles().database)
    newer(STEPS)
    with pytest.raises(CannotStart, match="must be upgraded first"):
        app(["report", "1"], standalone_mode=False)
    assert dump(LocalFiles().database) == before and copies() == []

    app(["restore", "1"], standalone_mode=False)
    shown = capsys.readouterr().out
    assert "The saved cases were upgraded" in shown and "no change that is still" in shown
    assert re.search(r"before-upgrade-[\d-]+-whodiffit\.db", shown)


def test_run_upgrades_before_it_reads_the_case(newer, tmp_path, capsys):
    with open_database():
        pass
    newer(STEPS)
    with pytest.raises(Exception, match="case folder does not exist"):
        app(["run", str(tmp_path / "none"), "--no-ai"], standalone_mode=False)
    assert "The saved cases were upgraded" in capsys.readouterr().out and len(copies()) == 1
