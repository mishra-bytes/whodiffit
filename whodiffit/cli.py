"""The command line. Each command only shows, asks and starts the work."""

import getpass
import json
import os
import re
import signal
import sys
import termios
import traceback
import unicodedata
import warnings
import webbrowser
from importlib.metadata import version
from pathlib import Path
from threading import Thread
from typing import Annotated

import typer

from whodiffit.agent.provider import KEY_NAME, CannotUseModel, Haiku
from whodiffit.case import CaseError, load_case
from whodiffit.compare import names_in
from whodiffit.db import CannotStart, Database, ctrl_c_waits, nothing_saved, open_database
from whodiffit.investigation import ai_model, check_case, investigate, start_case
from whodiffit.limits import LimitReached
from whodiffit.redact import Hidden, Hider, SecretFound, UnsafeValue, check_saved
from whodiffit.report import save_report, shown_report
from whodiffit.runner.changes import check_restored, leftovers
from whodiffit.runner.guard import Declined, Refused

app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    # A crash report could show the variables of the program, and so a credential.
    pretty_exceptions_enable=False,
    pretty_exceptions_show_locals=False,
)

# These take no room on the screen, although Unicode does not call them control characters.
INVISIBLE = re.compile(
    "[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0"
    "\U000e0100-\U000e01ef]"
)


def printable(text: str) -> str:
    """Show control characters and invisible characters as codes, so they cannot act."""

    def shown(character: str) -> str:
        kind = unicodedata.category(character)
        is_odd = kind[0] == "C" or (kind[0] == "Z" and character != " ")
        if character != "\n" and (is_odd or INVISIBLE.match(character)):
            return f"\\u{{{ord(character):x}}}"
        return character

    return "".join(map(shown, text))


def forget_what_was_typed() -> None:
    """Nobody can have answered a question that was not shown yet."""
    termios.tcflush(sys.stdin, termios.TCIFLUSH)


class TooLate(Exception):
    """The user did not answer in time."""


class Screen:
    """The only way text gets to the terminal. The secrets of `database` are checked for."""

    database: Database | None = None
    hider: Hider = Hider([])  # until the credentials are known

    def _checked(self, text: str | Hidden) -> str:
        if self.database is not None and self.database.hider is not None:
            self.hider = self.database.hider
        return self.hider.second_check(text)

    def show(self, text: str | Hidden) -> None:
        typer.echo(printable(self._checked(text)))

    def ask(self, question: str) -> bool:
        """True only if a person at the terminal types `yes`."""
        self.show(question)
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            self.show("There is no person at the terminal, so the answer is no.")
            return False
        forget_what_was_typed()
        self.show("Type yes to approve. Anything else means no.")
        return sys.stdin.readline().strip() == "yes"

    def confirm_new_start(self, reason: str) -> bool:
        return self.ask(
            f"{reason} So whodiffit no longer knows whether an earlier case left something "
            "changed.\n\nHave you checked every test setup, and put back whatever was changed?"
        )

    def ask_text(self, question: str) -> str:
        """What a person at the terminal types. Empty if there is nobody."""
        is_person = sys.stdin.isatty() and sys.stdout.isatty()
        if is_person:
            forget_what_was_typed()
        self.show(question)
        if not is_person:
            return ""
        return sys.stdin.readline().rstrip("\n")

    def ask_secret(self, question: str, seconds: float | None = None) -> str:
        """What a person types without seeing it. Empty if there is nobody, or it took too long."""
        self.show(question)
        is_over = seconds is not None and seconds <= 0
        if is_over or not (sys.stdin.isatty() and sys.stdout.isatty()):
            return ""

        def too_late(*_: object) -> None:
            raise TooLate

        before = signal.signal(signal.SIGALRM, too_late)
        try:
            signal.setitimer(signal.ITIMER_REAL, seconds or 0)  # 0 means no limit
            with warnings.catch_warnings():
                # If the terminal cannot hide what is typed, nothing is asked.
                warnings.simplefilter("error", getpass.GetPassWarning)
                return getpass.getpass("(It is not shown.) ")
        except EOFError, TooLate, getpass.GetPassWarning:
            return ""
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, before)

    def show_error(self, text: str) -> None:
        try:
            text = self._checked(text)
        except SecretFound as found:
            text = str(found)
        typer.echo(printable(text), err=True)


screen = Screen()


def show_version(wanted: bool) -> None:
    if wanted:
        screen.show(version("whodiffit"))
        raise typer.Exit


@app.callback()
def whodiffit(
    version: Annotated[
        bool, typer.Option("--version", callback=show_version, is_eager=True, help="Show it.")
    ] = False,
) -> None:
    """Finds why an API integration works in one setup but fails in another."""


@app.command()
def check(folder: Annotated[Path, typer.Argument(help="The case folder.")]) -> None:
    """Checks a case folder and lists the differences. It sends nothing."""
    case = load_case(folder)
    with nothing_saved() as database:
        screen.database = database
        key = os.environ.get(KEY_NAME)
        check_case(case, database, os.environ, screen.ask, screen.show, screen.ask_secret, key)


@app.command()
def run(
    folder: Annotated[Path, typer.Argument(help="The case folder.")],
    no_ai: Annotated[bool, typer.Option("--no-ai", help="Search without an AI agent.")] = False,
) -> None:
    """Finds what causes the failure, and writes a report."""
    with open_database(screen.confirm_new_start, screen.show) as database:
        screen.database = database
        model = None if no_ai else model_or_none(database)
        case = load_case(folder)
        started = start_case(
            case,
            database,
            os.environ,
            screen.ask,
            screen.ask_text,
            screen.show,
            mode="no-ai" if model is None else "ai",
            ask_secret=screen.ask_secret,
            ai_key=os.environ.get(KEY_NAME),  # also without AI: it must not go to the tested API
        )
        try:
            investigate(started, database, screen.show, screen.ask, model)
            show_report(database, started.case_id)
            screen.show(f"You can read this again with `whodiffit report {started.case_id}`.")
        finally:  # also after Ctrl-C or a mistake in the program
            show_what_is_left(database, started.case_id)


def model_or_none(database: Database) -> Haiku | None:
    """None if the model cannot be used, and the user wants the search without AI instead."""
    try:
        return ai_model(os.environ, database)
    except CannotUseModel as problem:
        if screen.ask(f"{problem} Do you want to search without AI instead?"):
            return None
        raise CannotStart(f"{problem} Add --no-ai to search without AI.") from None


def show_what_is_left(database: Database, case_id: int) -> None:
    """The user must not leave without knowing it, so another Ctrl-C cannot cut this off."""
    with ctrl_c_waits():
        found = leftovers(database, case_id)
        if not found:
            return
        lines = ["\nWARNING: This may still be changed in your test setups:"]
        for change in found:
            steps = json.loads(check_saved(change["undo_steps"]))
            lines.append(f"  {steps['change']} in the {steps['setup']} setup")
        screen.show_error("\n".join(lines))
        screen.show_error(f"To see how to put it back, run `whodiffit restore {case_id}`.")


@app.command()
def report(case_id: Annotated[int, typer.Argument(help="The number of the case.")]) -> None:
    """Shows the saved report of a case."""
    with open_database() as database:
        show_report(database, case_id)


def show_report(database: Database, case_id: int) -> None:
    cases = database.select("cases", id=case_id)
    if not cases:
        raise CannotStart(f"There is no case {case_id}.")
    if cases[0]["state"] == "refused":
        raise CannotStart(f"Case {case_id} was refused before it started, so it has no report.")
    if not database.select("reports", case_id=case_id):  # the program crashed before it was saved
        save_report(database, case_id)
    (saved,) = database.select("reports", case_id=case_id)
    screen.show(shown_report(saved["markdown"]))


@app.command()
def restore(case_id: Annotated[int, typer.Argument(help="The number of the case.")]) -> None:
    """Shows how to undo leftover changes, then checks that they are undone."""
    with open_database(tell_of_upgrade=screen.show) as database:
        found = leftovers(database, case_id)
        if not found:
            screen.show(f"Case {case_id} has no change that is still to be undone.")
            return
        screen.show(
            "Put these back in your test setup, in this order. whodiffit changes nothing here."
        )
        for change in found:
            # The credentials are not known here, so saved text is checked by name and shape.
            steps = json.loads(check_saved(change["undo_steps"]))
            if change["kind"] == "created_item":
                value = f"there is no item with the marker {check_saved(change['marker'])}"
            elif change["original_value"] is None:
                value = "it did not exist"
            else:
                value = check_saved(change["original_value"], names_in(steps["change"]))
            screen.show(f"\nChange {change['id']} ({change['state']})\n  original: {value}")
            for name, part in steps.items():
                screen.show(f"  {name}: {json.dumps(part)}")
        folder = screen.ask_text(
            "\nWhen this is done, type the path of the case folder, to check it. Leave it empty to "
            "stop here."
        )
        if not folder:
            return
        case = load_case(Path(folder).expanduser())
        screen.show("")
        screen.database = database
        results = check_restored(
            case,
            case_id,
            database,
            os.environ,
            screen.ask,
            screen.ask_text,
            ask_secret=screen.ask_secret,
            kept_apart={KEY_NAME: os.environ.get(KEY_NAME)},
        )
        for number, is_restored in results.items():
            state = "is undone" if is_restored else "is NOT confirmed as undone"
            screen.show(f"Change {number} {state}.")
        if not all(results.values()):
            screen.show("The target stays blocked. Put it back, then run this command again.")
            raise typer.Exit(1)


@app.command()
def web() -> None:
    """Opens a local web page with all cases and reports. It only reads."""
    from whodiffit.web.app import serve  # only here, because loading it takes a moment

    def say_address(address: str) -> None:
        screen.show(
            f"The page is at {address}\nAnother person who is signed in to this computer at the "
            "same time could open it too. On a shared computer, use `whodiffit report` instead.\n"
            "Press Ctrl-C to stop it."
        )
        # A browser in the terminal keeps this waiting, and the page must answer meanwhile.
        Thread(target=webbrowser.open, args=(address,), daemon=True).start()

    serve(say_address)


# Their messages are written by our own code and hold no value from a case.
SAFE_ERRORS = (CaseError, CannotStart, Declined, LimitReached, Refused, SecretFound, UnsafeValue)


def main() -> None:
    try:
        app()
    except SAFE_ERRORS as error:
        screen.show_error(str(error))
        sys.exit(1)
    except Exception as error:
        # Say only where the program stopped. The message of the error could hold a secret.
        lines = [f"whodiffit stopped because of a mistake in the program ({type(error).__name__})."]
        for frame in traceback.extract_tb(error.__traceback__):
            lines.append(f"  {Path(frame.filename).name}, line {frame.lineno}")
        screen.show_error("\n".join(lines))
        sys.exit(1)
