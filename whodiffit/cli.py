"""The command line. Later steps add their commands here."""

import re
import sys
import traceback
import unicodedata
from importlib.metadata import version
from pathlib import Path
from typing import Annotated

import typer

from whodiffit.case import CaseError
from whodiffit.db import CannotStart
from whodiffit.limits import LimitReached
from whodiffit.redact import Hidden, Hider, SecretFound, UnsafeValue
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


class Screen:
    """The only way text gets to the terminal. `hider` is set once the credentials are known."""

    hider: Hider = Hider([])

    def show(self, text: str | Hidden) -> None:
        typer.echo(printable(self.hider.second_check(text)))

    def ask(self, question: str) -> bool:
        """True only if a person at the terminal types `yes`."""
        self.show(question)
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            self.show("There is no person at the terminal, so the answer is no.")
            return False
        self.show("Type yes to approve. Anything else means no.")
        return sys.stdin.readline().strip() == "yes"

    def show_error(self, text: str) -> None:
        try:
            text = self.hider.second_check(text)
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
