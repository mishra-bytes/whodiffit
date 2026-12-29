"""The sample cases in `examples/` work as they are described there."""

import json
import re
import shutil
import tomllib
from pathlib import Path

import pytest

from practice_api.launcher import PracticeApi
from whodiffit.case import LimitsInFile, ReplyCheck, Rules, ServerChange, Target, load_case
from whodiffit.compare import compare_setups
from whodiffit.db import open_database
from whodiffit.investigation import investigate, start_case, warnings_about
from whodiffit.report import verified

PROJECT = Path(__file__).parents[1]
EXAMPLES = PROJECT / "examples"
CAUSES = {
    "missing-permission": {"/permissions/orders_read"},
    "two-causes-together": {"/request/headers/x-api-version", "/settings/region"},
}
# Where a user reads which credentials to set.
STEPS = {"missing-permission": "README.md", "two-causes-together": "examples/README.md"}


def test_every_sample_is_described_and_tested():
    folders = {folder.name for folder in EXAMPLES.iterdir() if folder.is_dir()}
    text = (EXAMPLES / "README.md").read_text("utf-8")
    assert folders == CAUSES.keys() and all(f"[`{name}`]" in text for name in folders)


@pytest.mark.parametrize("name", CAUSES)
def test_a_sample_is_solved_without_ai(tmp_path, name):
    sample, folder = EXAMPLES / name, tmp_path / "case"
    steps = (PROJECT / STEPS[name]).read_text("utf-8")
    tokens = dict(re.findall(r"export (CUSTOMER_._TOKEN)=(\S+)", steps))
    assert len(tokens) == 2 and f"examples/{name}/practice-api.toml" in steps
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
    (cause,) = verified(content)
    assert {paths[number] for number in cause["differences"]} == CAUSES[name]
    assert len(paths) == 3


def test_the_first_sample_explains_every_field(tmp_path):
    folder = shutil.copytree(EXAMPLES / "missing-permission" / "case", tmp_path / "case")
    text = (folder / "case.toml").read_text("utf-8")
    fields = {
        field.alias or name
        for part in (Rules, Target, ReplyCheck, ServerChange, LimitsInFile)
        for name, field in part.model_fields.items()
    }
    assert {name for name in fields if not re.search(rf"\b{name}\b", text)} == set()

    # The optional lines can be used as they are, when the `# ` before them is taken away.
    (folder / "case.toml").write_text(re.sub(r"(?m)^# (?=\w+ = |\[)", "", text))
    more = tomllib.loads((folder / "case.toml").read_text("utf-8"))
    assert {"hidden_values", "groups", "limits"} <= more.keys()
    assert load_case(folder).rules.limits.requests == 600
