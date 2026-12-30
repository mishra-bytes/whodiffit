"""What the tests of changes and of blocked targets share."""

import pytest
from started_case import StartedCase

from whodiffit.db import open_database


@pytest.fixture
def database():
    with open_database() as opened:
        yield opened


@pytest.fixture
def start(tmp_path, request):
    def start_case(address: str, database=None, **options) -> StartedCase:
        # Some tests open the database themselves, to do it a second time.
        database = database or request.getfixturevalue("database")
        return StartedCase(tmp_path / "case", database, address, **options)

    return start_case
