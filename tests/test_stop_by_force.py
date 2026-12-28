"""The program that stops whodiffit by force, tried on one request."""

import pytest
from small_server import SmallServer
from stop_by_force import stop_by_force

from whodiffit.db import open_database

SEND = """
from pathlib import Path
from started_case import StartedCase
from whodiffit.db import open_database
with open_database() as database:
    started = StartedCase(Path({folder!r}), database, {address!r})
    print("approved", flush=True)
    started.send()
    print("sent", flush=True)
"""
RESERVE = "whodiffit.limits:Limits.reserve_request"
EXCHANGE = "whodiffit.runner.http:exchange"


@pytest.mark.parametrize(
    ("function", "when", "rows", "received", "replies"),
    [
        (RESERVE, "before", 0, 0, 0),
        (RESERVE, "after", 1, 0, 0),
        (EXCHANGE, "before", 1, 0, 0),
        (EXCHANGE, "after", 1, 1, 0),
    ],
)
def test_the_real_program_stops_at_the_chosen_moment(
    tmp_path, function, when, rows, received, replies
):
    with SmallServer() as server:
        program = SEND.format(folder=str(tmp_path / "case"), address=server.address)
        assert stop_by_force(program, function, when) == "approved\n"
        assert len(server.requests) == received
    with open_database() as database:
        saved = database.select("requests")
    assert len(saved) == rows
    assert sum(row["response_json"] is not None for row in saved) == replies


def test_a_moment_that_never_comes_is_an_error(tmp_path):
    with SmallServer() as server:
        program = SEND.format(folder=str(tmp_path / "case"), address=server.address)
        with pytest.raises(AssertionError, match="ended before"):
            stop_by_force(program, RESERVE, "before", call=2)
