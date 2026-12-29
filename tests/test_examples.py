"""The sample cases in `examples/` work as they are described there."""

import json
import shutil
from pathlib import Path

import pytest

from practice_api.fault_file import load_fault
from practice_api.launcher import PracticeApi
from whodiffit.case import load_case
from whodiffit.compare import compare_setups
from whodiffit.db import open_database
from whodiffit.investigation import investigate, start_case, warnings_about
from whodiffit.report import verified

EXAMPLES = Path(__file__).parents[1] / "examples"
CAUSES = {
    "missing-permission": {"/permissions/orders_read"},
    "two-causes-together": {"/request/headers/x-api-version", "/settings/region"},
}


def test_every_sample_is_described_and_tested():
    folders = {folder.name for folder in EXAMPLES.iterdir() if folder.is_dir()}
    text = (EXAMPLES / "README.md").read_text("utf-8")
    assert folders == CAUSES.keys() and all(f"[`{name}`]" in text for name in folders)


@pytest.mark.parametrize("name", CAUSES)
def test_a_sample_is_solved_without_ai(tmp_path, name):
    sample, folder = EXAMPLES / name, tmp_path / "case"
    fault = load_fault(sample / "practice-api.toml")
    tokens = {
        "CUSTOMER_A_TOKEN": fault.customers.working.token,
        "CUSTOMER_B_TOKEN": fault.customers.failing.token,
    }
    shutil.copytree(sample / "case", folder)
    texts = "".join(file.read_text("utf-8") for file in folder.rglob("*") if file.is_file())
    assert not any(token in texts for token in tokens.values())
    with (
        PracticeApi(sample / "practice-api.toml", tmp_path / "requests.jsonl") as api,
        open_database() as database,
    ):
        rules = folder / "case.toml"
        rules.write_text(rules.read_text("utf-8").replace("http://127.0.0.1:8000", api.address))
        case = load_case(folder)
        assert warnings_about(case, compare_setups(case)) == []
        started = start_case(case, database, tokens, lambda question: True)
        investigate(started, database, lambda text: None)
        content = json.loads(database.select("reports")[0]["content_json"].text)
        assert {change["state"] for change in database.select("changes")} == {"restored"}
    paths = {each["number"]: each["path"] for each in content["differences"]}
    assert {paths[number] for number in verified(content)[0]["differences"]} == CAUSES[name]
    assert len(paths) == 3
