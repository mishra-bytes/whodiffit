"""All database reads and writes, and the lock (docs/ARCHITECTURE.md sections 4 and 12).

Text that is not one of the code's own fixed words is written only if it is `Hidden`, and comes back
as `Hidden`. Every text is checked for known secrets once more just before it is written.
"""

import fcntl
import os
import re
import secrets
import sqlite3
import string
import sys
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from signal import SIG_BLOCK, SIG_SETMASK, SIGINT, pthread_sigmask
from typing import Literal

from whodiffit.redact import Hidden, Hider, has_a_part_left_out

# Each change of the tables since version 1 is one step here: the number before it, and its SQL. A
# step that was released is never edited. `tests/schemas/` keeps the tables of each number.
UPGRADES: dict[int, str] = {}
SCHEMA_NUMBER = 1 + len(UPGRADES)

# Words that our own code writes. Everything else in a text column can hold case data.
FIXED_WORDS = {
    "mode", "state", "role", "change_type_in_working", "change_type_in_failing", "group_kind",
    "suggested_by", "label", "label_reason", "kind", "result", "made_by", "purpose", "limit_used",
    "decision", "stop_reason", "invalid_reason",
    "target",  # only keyed fingerprints, see docs/SECURITY.md section 5.2
}  # fmt: skip

# A space or another sign as it is written in JSON, and in an address after `%`.
CODES = ["n", "r", "t", *(f"{ord(sign):02x}" for sign in f"{string.punctuation} \n\r\t")]

type Value = int | float | str | Hidden | None

# SQLite makes a small file beside the database to open it. On a full disk it cannot.
CANNOT_WRITE = (sqlite3.SQLITE_FULL, sqlite3.SQLITE_IOERR_WRITE, sqlite3.SQLITE_IOERR_SHMSIZE)


class CannotStart(Exception):
    """whodiffit must not send anything. The message is safe to show and says what to do."""


class RecordLost(CannotStart):
    """The record of unfinished changes is lost, and the user has not confirmed a new start."""


@contextmanager
def ctrl_c_waits() -> Iterator[None]:
    """Ctrl-C has its effect only at the end of the block, which must be a short one."""
    before = pthread_sigmask(SIG_BLOCK, ())
    try:
        pthread_sigmask(SIG_BLOCK, {SIGINT})
        yield
    finally:
        pthread_sigmask(SIG_SETMASK, before)


class Database:
    """An open database. `hider` is set once the credentials of the case are known."""

    def __init__(
        self, connection: sqlite3.Connection, hider: Hider | None = None, key: bytes = b""
    ):
        self._connection = connection
        self.hider = hider
        self.key = key  # makes the fingerprints of targets
        connection.row_factory = sqlite3.Row
        for setting in ("foreign_keys = ON", "journal_mode = WAL", "synchronous = FULL"):
            connection.execute(f"PRAGMA {setting}")
        if sys.platform == "darwin":  # without these, macOS may keep a write in the disk's cache
            connection.execute("PRAGMA fullfsync = ON")
            connection.execute("PRAGMA checkpoint_fullfsync = ON")

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Everything inside is saved together, and is on the disk when the block ends.

        If Ctrl-C left a transaction open, nothing could be saved after it, and so nothing could be
        undone.
        """
        with ctrl_c_waits():
            try:
                self._connection.execute("BEGIN IMMEDIATE")
                yield
                self._connection.execute("COMMIT")
            except BaseException:
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise

    def insert(self, table: str, **values: Value) -> int:
        columns = self._known_columns(table, values)
        marks = ", ".join("?" * len(columns))
        cursor = self._connection.execute(
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({marks})", self._checked(values)
        )
        return cursor.lastrowid

    def update(self, table: str, row_id: int, **values: Value) -> None:
        columns = ", ".join(f"{column} = ?" for column in self._known_columns(table, values))
        cursor = self._connection.execute(
            f"UPDATE {table} SET {columns} WHERE id = ?", [*self._checked(values), row_id]
        )
        if cursor.rowcount != 1:
            raise LookupError(f"{table} has no row {row_id}")

    def select(self, table: str, **equals: Value) -> list[dict[str, Value]]:
        """The rows where these columns have these values, oldest first."""
        columns = [f"{column} IS ?" for column in self._known_columns(table, equals)]
        rows = self._connection.execute(
            f"SELECT * FROM {table} WHERE {' AND '.join(columns) or 'TRUE'} ORDER BY rowid",
            self._checked(equals),
        )
        return [{name: from_row(name, row[name]) for name in row.keys()} for row in rows]

    def rows_with(self, case_id: int, folder: str, word: str) -> list[int]:
        """The rows of `source_text` that have a word, in the files of one folder or of all.

        The index reads `\\nmissing` in a log as the word `nmissing`, and `%20missing` as the word
        `20missing`. So these are looked up too, and then the text shows what they really are.
        """

        def found(columns: str, words: list[str]) -> sqlite3.Cursor:
            return self._connection.execute(
                f"SELECT {columns} FROM source_text WHERE source_text MATCH ? AND case_id = ?"
                " AND substr(source_file, 1, ?) = ?",
                # In quotation marks, a word is no syntax.
                [" OR ".join(f'"{each}"' for each in words), case_id, len(folder), folder],
            )

        rows = {row["rowid"] for row in found("rowid", [word])}
        after_a_code = re.compile(
            rf"(?:\\[nrt]|%[0-9a-f]{{2}}){re.escape(plain_letters(word))}(?![^\W_])"
        )
        for row in found("rowid, text", [f"{code}{word}" for code in CODES]):
            if after_a_code.search(plain_letters(row["text"])):
                rows.add(row["rowid"])
        return sorted(rows)

    def text_row(self, row_id: int) -> dict[str, Value]:
        """One row of `source_text`, with its number as `row`."""
        return next(self._text_rows("rowid = ?", [row_id]))

    def text_beside(
        self, row: dict[str, Value], step: Literal[-1, 1]
    ) -> Iterator[dict[str, Value]]:
        """The rows of the same file before or after this one, the nearest first."""
        side, order = ("<", "DESC") if step == -1 else (">", "ASC")
        for other in self._text_rows(f"rowid {side} ? ORDER BY rowid {order}", [row["row"]]):
            if any(other[name] != row[name] for name in ("case_id", "source_file")):
                return  # the rows of one file are saved together
            yield other

    def _text_rows(self, condition: str, values: list[int]) -> Iterator[dict[str, Value]]:
        for row in self._connection.execute(
            f"SELECT rowid AS row, * FROM source_text WHERE {condition}", values
        ):
            yield {name: from_row(name, row[name]) for name in row.keys()}

    def left_out(self, case_id: int) -> list[str]:
        """Where a part of the saved text is missing, because it could not be hidden reliably."""
        places = {
            "a setup file": "SELECT content_json FROM setups WHERE case_id = ?",
            "a request": "SELECT request_json FROM requests WHERE case_id = ?",
            "a reply": "SELECT response_json FROM requests WHERE case_id = ?",
        }
        found = {
            place: self._connection.execute(query, [case_id]) for place, query in places.items()
        }
        names = [
            place
            for place, rows in found.items()
            if any(has_a_part_left_out(text) for (text,) in rows if text is not None)
        ]
        files = self._connection.execute(
            "SELECT source_file, text FROM source_text WHERE case_id = ? ORDER BY rowid", [case_id]
        )
        names += [file for file, text in files if has_a_part_left_out(text)]
        return list(dict.fromkeys(names))

    def next_number(self, table: str, column: str, case_id: int) -> int:
        self._known_columns(table, {column: None})
        found = self._connection.execute(
            f"SELECT coalesce(max({column}), 0) + 1 FROM {table} WHERE case_id = ?", [case_id]
        )
        return found.fetchone()[0]

    def used(self, case_id: int) -> tuple[int, int, int]:
        """Request attempts, AI calls and AI cost of a case. `restore` has its own small limit."""
        requests = self._connection.execute(
            "SELECT count(*) FROM requests WHERE case_id = ? AND limit_used != 'restore'", [case_id]
        ).fetchone()[0]
        calls, cost = self._connection.execute(
            "SELECT count(*), coalesce(sum(cost), 0) FROM steps"
            " WHERE case_id = ? AND kind = 'reply'",
            [case_id],
        ).fetchone()
        return requests, calls, cost

    def needed_for_undo(self, case_id: int) -> tuple[int, float]:
        """The requests and seconds that undoing every open change of a case can take."""
        found = self._connection.execute(
            "SELECT coalesce(sum(reserve_requests), 0), coalesce(sum(reserve_seconds), 0.0)"
            " FROM changes JOIN tests ON tests.id = changes.test_id"
            " WHERE tests.case_id = ? AND changes.state != 'restored'",
            [case_id],
        )
        return tuple(found.fetchone())

    def close(self) -> None:
        self._connection.close()

    def _known_columns(self, table: str, values: dict[str, Value]) -> list[str]:
        """Names of tables and columns cannot be parameters, so only real ones are accepted."""
        rows = self._connection.execute("SELECT name FROM pragma_table_info(?)", [table])
        if unknown := values.keys() - {row["name"] for row in rows}:
            raise LookupError(f"{table} has no column {sorted(unknown)}")
        return list(values)

    def _checked(self, values: dict[str, Value]) -> list[int | float | str | None]:
        return [self._checked_value(column, value) for column, value in values.items()]

    def _checked_value(self, column: str, value: Value) -> int | float | str | None:
        if not isinstance(value, str | Hidden):
            return value
        if isinstance(value, str) and column not in FIXED_WORDS:
            raise TypeError(f"{column} can hold case data, so its secrets must be hidden first")
        if self.hider is not None:
            return self.hider.second_check(value)
        if isinstance(value, Hidden):
            raise TypeError(f"{column} cannot be checked before the secrets of the case are known")
        return value


def plain_letters(text: str) -> str:
    """In small letters and without accents, as the index reads them."""
    divided = unicodedata.normalize("NFD", text.lower())
    return "".join(each for each in divided if unicodedata.category(each) != "Mn")


def from_row(column: str, value: int | float | str | None) -> Value:
    return Hidden(value) if isinstance(value, str) and column not in FIXED_WORDS else value


# --- The files in ~/.whodiffit (docs/SECURITY.md sections 4.5 and 5.1)


class LocalFiles:
    """Every whodiffit process of this user shares these files, whichever case it runs."""

    def __init__(self):
        self.folder = Path.home() / ".whodiffit"
        self.database = self.folder / "whodiffit.db"
        self.database_parts = [
            self.database,
            self.folder / "whodiffit.db-wal",
            self.folder / "whodiffit.db-shm",
        ]
        self.key = self.folder / "key"
        self.lock = self.folder / "lock"


def no_confirmation(reason: str) -> bool:
    return False


@contextmanager
def open_database(
    confirm_new_start: Callable[[str], bool] = no_confirmation,
    tell_of_upgrade: Callable[[str], None] | None = None,
) -> Iterator[Database]:
    """Take the lock and open the database of this user, or stop before anything is sent.

    If the record of unfinished changes is lost, `confirm_new_start` gets the reason. It may return
    True only after the user typed that every test setup was checked and put back.

    Only a command that gives `tell_of_upgrade` may upgrade the database of an older version.
    """
    own = LocalFiles()
    lock = take_lock(own)
    try:
        if reason := why_the_record_is_lost(own):
            if not confirm_new_start(reason):
                raise RecordLost(
                    f"{reason} The record of unfinished changes is lost, so nothing was sent. "
                    "Check that every test setup has its original settings, then start again and "
                    "confirm this."
                )
            start_a_new_record(own)
        number = saved_number(own)
        if number < SCHEMA_NUMBER and tell_of_upgrade is not None:
            tell_of_upgrade(upgrade(own, number))
        else:
            refuse_another_version(number)
        database = Database(connect(own.database), key=own.key.read_bytes())
        try:
            mark_crashed_cases(database)
            yield database
        finally:
            database.close()
    finally:
        os.close(lock)  # also releases the lock, as a crash does


def mark_crashed_cases(database: Database) -> None:
    """Whoever opens the database holds the lock, so a case that still runs has crashed."""
    with database.transaction():
        for case in database.select("cases", state="running"):
            database.update(
                "cases", case["id"], state="stopped", stop_reason="The program crashed."
            )
            for test in database.select("tests", case_id=case["id"], state="running"):
                database.update(
                    "tests",
                    test["id"],
                    state="unfinished",
                    valid=0,
                    invalid_reason="The program crashed.",
                )
        # Nobody knows whether the last request took effect, also if a reply was saved.
        for state in ("attempted", "undoing"):
            for change in database.select("changes", state=state):
                database.update("changes", change["id"], state="unknown")


def take_lock(own: LocalFiles) -> int:
    """Make the files on first use, then take the lock. Returns the open lock file."""
    own.folder.mkdir(mode=0o700, exist_ok=True)
    own.folder.chmod(0o700)
    folder = os.open(own.folder, os.O_RDONLY)
    try:
        fcntl.flock(folder, fcntl.LOCK_EX)  # two first uses at the same time take turns
        if not any(file.exists() for file in [*own.database_parts, own.key, own.lock]):
            make_key(own)
            make_database(own)
        lock = os.open(own.lock, os.O_RDWR | os.O_CREAT, 0o600)
    finally:
        os.close(folder)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(lock)
        raise CannotStart(
            "Another whodiffit is already running on this computer. Wait until it has finished, "
            "then try again."
        ) from None
    return lock


def connect(file: Path) -> sqlite3.Connection:
    """Open a file that exists. SQLite would quietly make a missing one."""
    return sqlite3.connect(f"{file.as_uri()}?mode=rw", uri=True, autocommit=True)


def make_private_file(file: Path, content: bytes = b"") -> None:
    descriptor = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as opened:
        opened.write(content)
        opened.flush()
        os.fsync(descriptor)


def make_key(own: LocalFiles) -> None:
    """The key of the fingerprints that recognise a target again (docs/SECURITY.md section 5.2)."""
    make_private_file(own.key, secrets.token_bytes(32))


def make_database(own: LocalFiles) -> None:
    # SQLite gives its extra files the same access rights as the database.
    make_private_file(own.database)
    database = Database(connect(own.database))
    make_tables(database)
    database.close()


def make_tables(database: Database) -> None:
    schema = files("whodiffit").joinpath("schema.sql").read_text("utf-8")
    database._connection.executescript(
        f"BEGIN IMMEDIATE; {schema}; PRAGMA user_version = {SCHEMA_NUMBER}; COMMIT;"
    )


@contextmanager
def nothing_saved() -> Iterator[Database]:
    """A database in memory, for a command that must not keep anything."""
    database = Database(sqlite3.connect(":memory:", autocommit=True), key=secrets.token_bytes(32))
    try:
        make_tables(database)
        yield database
    finally:
        database.close()


def why_the_record_is_lost(own: LocalFiles) -> str | None:
    """Look without changing anything. A damaged file must stay as it is."""
    if not own.database.exists():
        return "The database is missing."
    if not own.key.exists() or own.key.stat().st_size != 32:
        return "The key file that recognises blocked targets is missing or damaged."
    try:
        connection = connect(own.database)
        try:
            healthy = connection.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            number = number_of(connection)
        finally:
            connection.close()
    except sqlite3.DatabaseError as error:
        if error.sqlite_errorcode == sqlite3.SQLITE_BUSY:
            raise CannotStart(
                "Another program is using the database. Close it, then try again."
            ) from None
        if error.sqlite_errorcode in CANNOT_WRITE:
            raise CannotStart(
                "The saved cases cannot be opened, because nothing can be written to the disk. "
                "They are unchanged, and nothing was sent. Please free some space, then try again."
            ) from None
        return "The database is damaged and cannot be opened."
    if not healthy or number < 1:
        return "The database is damaged."
    return None


def number_of(connection: sqlite3.Connection) -> int:
    return connection.execute("PRAGMA user_version").fetchone()[0]


def saved_number(own: LocalFiles) -> int:
    connection = connect(own.database)
    try:
        return number_of(connection)
    finally:
        connection.close()


def refuse_another_version(number: int) -> None:
    if number > SCHEMA_NUMBER:
        raise CannotStart(
            f"The database has version {number}, and this whodiffit knows only version "
            f"{SCHEMA_NUMBER}. Use the whodiffit that made it, or a newer one."
        )
    if number < SCHEMA_NUMBER:
        raise CannotStart(
            "The saved cases are from an older whodiffit and must be upgraded first. The next "
            "`whodiffit run` or `whodiffit restore` does this, and keeps a copy of the old ones."
        )


def no_end_of_the_transaction(action: int, *_: str | None) -> int:
    """A step with a COMMIT in it would leave the cases half upgraded if a later one fails."""
    return sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_TRANSACTION else sqlite3.SQLITE_OK


def upgrade(own: LocalFiles, number: int) -> str:
    """All steps together or none. Returns what the user should know."""
    now = datetime.now(UTC).strftime("%Y-%m-%d-%H%M%S-%f")
    copy = own.folder / f"before-upgrade-{now}-{own.database.name}"
    try:
        copy_database(own, copy)
        connection = connect(own.database)
        try:
            database = Database(connection)
            # A step may have to make a table again, and other tables point to it meanwhile.
            connection.execute("PRAGMA foreign_keys = OFF")
            with database.transaction():
                connection.set_authorizer(no_end_of_the_transaction)
                try:
                    for each in range(number, SCHEMA_NUMBER):
                        connection.executescript(UPGRADES[each])
                finally:
                    connection.set_authorizer(None)
                if connection.execute("PRAGMA foreign_key_check").fetchone():
                    raise sqlite3.IntegrityError("a row points to nothing")
                connection.execute(f"PRAGMA user_version = {SCHEMA_NUMBER}")
        finally:
            connection.close()
    except (sqlite3.Error, OSError) as problem:
        copy.unlink(missing_ok=True)  # the database is as it was
        raise CannotStart(
            f"The saved cases could not be upgraded ({type(problem).__name__}). They are "
            "unchanged, and nothing was sent. Check that the disk has free space. If it happens "
            "again, use the older whodiffit."
        ) from None
    return (
        f"The saved cases were upgraded for this version of whodiffit. The old ones are in {copy}. "
        "You can delete that file when you no longer need it."
    )


def copy_database(own: LocalFiles, copy: Path) -> None:
    """With SQLite itself, because recent changes can still be in the file beside the database."""
    make_private_file(copy)
    source, target = connect(own.database), connect(copy)
    try:
        source.backup(target)
        target.execute("PRAGMA journal_mode = DELETE")  # so that the copy is one file
    finally:
        source.close()
        target.close()
    with copy.open("rb") as written:
        os.fsync(written.fileno())


@contextmanager
def open_to_read() -> Iterator[Database | None]:
    """The saved cases for the web page, all from the same moment. None if there are none yet.

    It cannot change anything, so it takes no lock and also works while a case is running.
    """
    file = LocalFiles().database
    if not file.exists():
        yield None
        return
    connection = sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True, autocommit=True)
    try:
        number = number_of(connection)
        if number < 1:  # the file is empty or cut short
            raise sqlite3.DatabaseError("not a database of whodiffit")
        refuse_another_version(number)
        # The credentials are not known here, so text is checked by field name and shape.
        database = Database(connection, Hider([]))
        connection.execute("BEGIN")
        yield database
    finally:
        connection.close()


def start_a_new_record(own: LocalFiles) -> None:
    """Keep what is left under a new name, so that it can still be examined."""
    now = datetime.now(UTC).strftime("%Y-%m-%d-%H%M%S-%f")
    for file in [*own.database_parts, own.key]:
        if file.exists():
            file.rename(file.with_name(f"damaged-{now}-{file.name}"))
    make_key(own)
    make_database(own)
