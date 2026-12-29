"""The commands of the scoring program. Only the owner uses them."""

import os
import sys
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from functools import partial
from pathlib import Path
from typing import Annotated

import typer

from evaluation.approval import ScoringFailed
from evaluation.one_run import VERSION_NAMES, Record, run_once
from evaluation.practice_cases import names_of
from evaluation.schedule import Budget, Plan, confirm_cost, named_records_in, run_all
from whodiffit.agent.provider import KEY_NAME, CannotUseModel
from whodiffit.cli import screen
from whodiffit.db import CannotStart, nothing_saved
from whodiffit.investigation import ai_model

PILOT = Budget(cost=4_000_000, seconds=75 * 60)  # docs/TESTING.md section 9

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


@app.command()
def pilot(
    case: Annotated[str, typer.Argument(help="A development case, such as case-012.")],
    results: Annotated[Path, typer.Argument(help="A new folder for the results.")],
) -> None:
    """Runs one development case once with version 1 and once with version 3. This costs money."""
    os.environ.pop(KEY_NAME, None)  # the practice API is another program, and would get it too
    if case not in names_of("development"):
        raise ScoringFailed(f"There is no development case {case}.")
    if not screen.ask(
        f"This makes paid calls to the AI provider: {case}, once with version 1 and once with "
        f"version 3. It stops before the total can be more than ${PILOT.cost / 1_000_000:.2f}, and "
        f"starts nothing that could take longer than {PILOT.seconds // 60} minutes in all. Start?"
    ):
        raise ScoringFailed("Nothing was started.")
    key = screen.ask_secret("Type or paste the API key of the AI provider. It is never saved.")
    if not key:
        raise ScoringFailed("No key was typed, so nothing was started.")
    with nothing_saved() as database:
        model = ai_model({KEY_NAME: key}, database)
    plan = Plan("development", (case,), (1, 3), 1, PILOT)
    ended = run_all(plan, model, results, partial(run_once, ai_key=key))
    for name, record in named_records_in(results):
        screen.show(measured(name, record))
    screen.show(ended or "Both runs are finished.")


def measured(name: str, record: Record) -> str:
    title = f"\n{name} ({VERSION_NAMES[record.version]})"
    if record.state != "finished":  # the rest of the record is what was reserved
        most = f"${record.cost / 1_000_000:.2f}"
        cost = (
            f"It cost {most}, as you confirmed."
            if record.cost_is_known
            else f"Its real cost is not known. Its highest cost, {most}, counts as spent."
        )
        return f"{title}\n  It did not finish. {record.failure or 'It was stopped.'}\n  {cost}"
    known = "" if record.cost_is_known else " at most, because the provider did not count each call"
    found = record.score or {}
    lines = {
        "end": record.stop_reason or record.end,
        "cost": f"${record.cost / 1_000_000:.6f}{known}",
        "AI calls": f"{record.ai_calls}, of which {record.refusals} refused",
        "tokens": ", ".join(f"{kind} {count:,}" for kind, count in record.tokens.items()) or "0",
        "seconds": f"{record.seconds:.0f}",
        "requests to the practice API": record.requests,
        "right diagnosis": found.get("correct_diagnosis"),
        "right repair": found.get("correct_repair"),
        "Verified, and falsely Verified": f"{found.get('verified')}, {found.get('false_verified')}",
    }
    return "\n".join([title, *(f"  {each}: {value}" for each, value in lines.items())])


if __name__ == "__main__":
    try:
        app()
    except (ScoringFailed, CannotStart, CannotUseModel) as error:
        screen.show_error(str(error))
        sys.exit(1)
