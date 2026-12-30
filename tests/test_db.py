"""The database, the lock, and the files in ~/.whodiffit."""

import contextlib
import inspect
import resource
import signal
import sqlite3
import subprocess
import sys

import pytest

from whodiffit import db
from whodiffit.db import CannotStart, LocalFiles, RecordLost, open_database
from whodiffit.redact import Hidden, Hider, Known, SecretFound

TOKEN = "made-up-token-1"
HOLD_THE_LOCK = """
import sys, time
from whodiffit.db import open_database
with open_database() as database:
    print("open", flush=True)
    sys.stdin.read()
"""


def new_case(database, **values):
    return database.insert("cases", state="running", started_at=1.0, **values)


@pytest.fixture
def database():
    with open_database() as opened:
        opened.hider = Hider([Known(TOKEN, "CUSTOMER_A_TOKEN", is_credential=True)])
        yield opened


# --- What is written


def test_text_is_written_only_when_its_secrets_are_hidden(database):
    with pytest.raises(TypeError, match="must be hidden first"):
        new_case(database, name="plain text")
    case = new_case(database, name=database.hider.hide(f"case with {TOKEN}"))
    (row,) = database.select("cases", id=case)
    assert row["name"] == Hidden("case with [CUSTOMER_A_TOKEN]")
    assert row["state"] == "running"  # one of the code's own words


def test_a_secret_that_the_first_step_missed_is_not_written(database):
    with pytest.raises(SecretFound):
        new_case(database, name=Hidden(f"missed {TOKEN}"))
    with pytest.raises(SecretFound), database.transaction():
        new_case(database)
        new_case(database, name=Hidden(f"missed {TOKEN}"))
    assert database.select("cases") == []


def test_case_text_is_not_written_before_the_secrets_are_known(database):
    database.hider = None
    with pytest.raises(TypeError, match="before the secrets"):
        new_case(database, name=Hidden("a name"))
    new_case(database)


def test_missing_and_null_are_two_values(database):
    case = new_case(database)
    types = {"change_type_in_working": "manual", "change_type_in_failing": "automatic"}
    row = database.insert(
        "differences",
        case_id=case,
        path=Hidden("/settings/region"),
        failing_value=Hidden("null"),
        changes_every_run=0,
        **types,
    )
    (saved,) = database.select("differences", id=row)
    assert (saved["working_value"], saved["failing_value"]) == (None, Hidden("null"))


def test_only_known_tables_and_columns_are_accepted(database):
    for call in (
        lambda: database.insert("cases", **{"state) VALUES ('running'); --": 1}),
        lambda: database.insert("nothing", id=1),
        lambda: database.select("cases", nothing=1),
    ):
        with pytest.raises(LookupError):
            call()
    with pytest.raises(LookupError):
        database.update("cases", 99, state="stopped")


def test_the_tables_refuse_wrong_data(database):
    case = new_case(database)
    setup = {"case_id": case, "target": Hidden("t"), "content_json": Hidden("{}")}
    database.insert("setups", role="working", **setup)
    for table, row in (
        ("setups", {"role": "working", **setup}),  # a second working setup
        ("setups", {"role": "other", **setup}),
        ("setups", {"role": "failing", **setup, "case_id": 99}),  # no such case
        ("steps", {"case_id": case, "number": 1, "kind": "reply", "cost": -1}),
    ):
        with pytest.raises(sqlite3.IntegrityError):
            database.insert(table, **row)


def test_a_block_is_saved_completely_or_not_at_all(database):
    with pytest.raises(KeyError), database.transaction():
        new_case(database)
        raise KeyError("made up")
    assert database.select("cases") == []


def test_ctrl_c_never_leaves_a_block_half_saved(database):
    """Pressed at each line in turn. Otherwise nothing could be undone or saved after it."""
    files = {contextlib.__file__, inspect.getfile(db), __file__}

    def save_two() -> None:
        with database.transaction():
            new_case(database)
            new_case(database)

    def press_at(number: int) -> bool:
        lines = 0

        def follow(frame, event, _):
            nonlocal lines
            if frame.f_code.co_filename not in files:
                return None
            if event == "line":
                lines += 1
                if lines == number:
                    signal.raise_signal(signal.SIGINT)
            return follow

        before = sys.gettrace()
        try:
            sys.settrace(follow)
            save_two()
        except KeyboardInterrupt:
            sys.settrace(before)
            # Here and not later, because undoing starts while the error is still being handled.
            with database.transaction():  # an error if the other one is still open
                assert len(database.select("cases")) % 2 == 0
        finally:
            sys.settrace(before)
        return lines >= number

    number = 1
    while press_at(number):
        assert signal.SIGINT not in signal.pthread_sigmask(signal.SIG_BLOCK, ())
        number += 1
    assert number > 30 and database.select("cases")


def test_every_write_reaches_the_disk_before_the_next_step(database):
    def setting(name):
        return database._connection.execute(f"PRAGMA {name}").fetchone()[0]

    assert setting("synchronous") == 2  # FULL
    assert setting("journal_mode") == "wal"
    assert setting("foreign_keys") == 1
    if sys.platform == "darwin":
        assert setting("fullfsync") == setting("checkpoint_fullfsync") == 1


# --- The files and the lock


@pytest.mark.covers("SE-40")
def test_other_users_of_the_computer_cannot_open_the_files():
    LocalFiles().folder.mkdir(mode=0o755)
    with open_database() as database:
        new_case(database)
        own = LocalFiles()
        assert own.folder.stat().st_mode & 0o777 == 0o700
        files = {file.name: file.stat().st_mode & 0o777 for file in own.folder.iterdir()}
    names = {"whodiffit.db", "whodiffit.db-wal", "whodiffit.db-shm", "key", "lock"}
    assert files == dict.fromkeys(names, 0o600)


def test_a_second_investigation_cannot_start():
    first = subprocess.Popen(
        [sys.executable, "-c", HOLD_THE_LOCK],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert first.stdout.readline() == "open\n"
        with pytest.raises(CannotStart, match="already running"), open_database():
            pass
        first.send_signal(signal.SIGKILL)
        first.wait()
        with open_database():  # the system released the lock
            pass
    finally:
        first.kill()
        first.communicate()


def test_what_was_saved_is_still_there_the_next_time():
    with open_database() as database:
        case = new_case(database)
        key = LocalFiles().key.read_bytes()
    with open_database() as database:
        assert [row["id"] for row in database.select("cases")] == [case]
    assert LocalFiles().key.read_bytes() == key


def remove(own, *names):
    for name in names:
        (own.folder / name).unlink(missing_ok=True)


def everything(own):
    return {file.name: file.read_bytes() for file in own.folder.iterdir() if file.name != "lock"}


@pytest.mark.covers("SE-48")
@pytest.mark.parametrize("lost", [["whodiffit.db"], ["key"], ["whodiffit.db", "lock"]])
def test_nothing_starts_after_the_record_is_lost_until_the_user_confirms(lost):
    with open_database() as database:
        new_case(database)
    own = LocalFiles()
    remove(own, *lost)
    before = everything(own)
    for _ in range(2):
        with pytest.raises(RecordLost, match="nothing was sent"), open_database():
            pass
    assert everything(own) == before  # it was not quietly replaced

    reasons = []
    with open_database(lambda reason: reasons.append(reason) or True) as database:
        assert database.select("cases") == []
    assert len(reasons) == 1
    with open_database():  # the new record is accepted without asking again
        pass


def test_a_second_start_does_not_wait_while_the_first_asks_the_user():
    with open_database():
        pass
    remove(LocalFiles(), "whodiffit.db")

    def ask(reason):
        with pytest.raises(CannotStart, match="already running"), open_database():
            pass
        return True

    with open_database(ask):
        pass


def test_a_lost_lock_file_alone_loses_nothing():
    with open_database() as database:
        new_case(database)
    remove(LocalFiles(), "lock")
    with open_database() as database:
        assert len(database.select("cases")) == 1


@pytest.mark.covers("SE-49")
@pytest.mark.parametrize("damage", ["not a database", "empty", "broken inside"])
def test_a_damaged_database_is_kept_and_nothing_starts_until_the_user_confirms(damage):
    with open_database() as database:
        for _ in range(200):
            new_case(database)
    own = LocalFiles()
    content = own.database.read_bytes()
    middle = len(content) // 2
    damaged = {
        "not a database": b"not a database" * 100,
        "empty": b"",
        "broken inside": content[:4096] + b"\xff" * (len(content) - 4096),
    }[damage]
    assert middle > 4096
    own.database.write_bytes(damaged)
    with pytest.raises(RecordLost), open_database():
        pass
    assert own.database.read_bytes() == damaged

    with open_database(lambda reason: True) as database:
        assert database.select("cases") == []
    (kept,) = own.folder.glob("damaged-*-whodiffit.db")
    assert kept.read_bytes() == damaged


@pytest.mark.covers("SE-49")
def test_a_full_disk_is_not_a_damaged_database():
    """SQLite cannot make its small extra file then. The database itself is healthy."""
    with open_database() as database:
        database.insert("cases", state="finished", started_at=1.0)
    own, asked = LocalFiles(), []
    before = own.database.read_bytes()
    limits = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (16 * 1024, limits[1]))
    try:
        with pytest.raises(CannotStart, match="free some space") as stopped:
            with open_database(lambda reason: asked.append(reason) or True):
                pass
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, limits)
    assert not isinstance(stopped.value, RecordLost) and asked == []
    assert own.database.read_bytes() == before and not list(own.folder.glob("damaged-*"))
    with open_database() as database:
        assert len(database.select("cases")) == 1


def test_a_database_with_another_version_is_refused_and_not_changed():
    with open_database():
        pass
    own = LocalFiles()
    connection = sqlite3.connect(own.database)
    connection.execute("PRAGMA user_version = 99")
    connection.close()
    before = own.database.read_bytes()
    with pytest.raises(CannotStart, match="version 99") as error, open_database(lambda _: True):
        pass
    assert not isinstance(error.value, RecordLost)
    assert own.database.read_bytes() == before


def test_the_lock_is_released_after_an_error():
    with pytest.raises(KeyError), open_database():
        raise KeyError("made up")
    with open_database():
        pass
