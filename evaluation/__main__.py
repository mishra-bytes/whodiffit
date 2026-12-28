"""The commands of the scoring program. Only the owner uses them."""

import sys
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated

import typer

from evaluation.approval import ScoringFailed
from evaluation.schedule import confirm_cost
from whodiffit.cli import screen
from whodiffit.db import CannotStart

# As in whodiffit, a crash report could show the variables of the program.
app = typer.Typer(add_completion=False, no_args_is_help=True, pretty_exceptions_enable=False)


@app.callback()
def evaluation() -> None:
    """Compares the three versions of whodiffit on the practice cases."""


@app.command("confirm-cost")
def confirm(
    results: Annotated[Path, typer.Argument(help="The folder with the results.")],
    run: Annotated[str, typer.Argument(help="The run, such as 1-case-001-version-3-1.")],
    dollars: Annotated[str, typer.Argument(help="What it cost, from the provider's own page.")],
) -> None:
    """Confirms what a run cost, if the program could not find out. Then new runs may start."""
    try:
        cost = Decimal(dollars)
    except InvalidOperation:
        cost = Decimal(-1)
    if not (cost.is_finite() and cost >= 0):
        raise ScoringFailed("The cost must be a number of US dollars, such as 0.35.")
    if not screen.ask(f"Did you look up at the provider that {run} cost ${cost} in all?"):
        raise ScoringFailed("Nothing was confirmed, so no new run may start.")
    confirm_cost(results, run, int((cost * 1_000_000).to_integral_value(ROUND_CEILING)))
    screen.show("This is saved.")


if __name__ == "__main__":
    try:
        app()
    except (ScoringFailed, CannotStart) as error:
        screen.show_error(str(error))
        sys.exit(1)
