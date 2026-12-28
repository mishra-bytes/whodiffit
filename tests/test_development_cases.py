"""The 14 development cases: their answers are right, their folders give no answer away, and the
search without AI gets the expected label (docs/TESTING.md sections 4.3 and 5).
"""

import itertools
import json
import re
import shutil
import time
import tomllib
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

import pytest
from practice_shop import DEVELOPMENT
from scripted_model import COMPARE, ScriptedModel, asks, look_in, says, suggest, test_of

from practice_api.fault_file import MISSING as LEFT_OUT
from practice_api.fault_file import Fault, load_fault
from practice_api.launcher import PracticeApi
from whodiffit.agent.loop import Reply
from whodiffit.case import Case, ManualChange, load_case, read_evidence
from whodiffit.compare import MISSING, compare_setups
from whodiffit.db import open_database
from whodiffit.investigation import investigate, start_case, warnings_about
from whodiffit.limits import elapsed
from whodiffit.report import verified

test_of.__test__ = False  # its name starts like that of a test
ANSWERS = Path(__file__).parents[1] / "evaluation/answers/development"
NAMES = sorted(folder.name for folder in DEVELOPMENT.iterdir())
KINDS = {
    "One cause",
    "Combined causes",
    "Independent causes",
    "One setting hiding another",
    "Intermittent failure",
    "Misleading obvious cause",
    "Cannot be proven",
}
every_case = pytest.mark.parametrize("name", NAMES)


def answer_to(name: str) -> dict:
    return tomllib.loads((ANSWERS / f"{name}.toml").read_text("utf-8"))


def path_of(name: str, case: Case) -> str:
    """Where a setting of the fault file is in the case folder."""
    place, _, key = name.partition(".")
    if place == "setting":
        permissions = case.setups["working"].permissions or {}
        return f"/{'permissions' if key in permissions else 'settings'}/{key}"
    place = {"header": "headers"}.get(place, place)
    return f"/request/{place}/{key.replace('.', '/') if place == 'body' else key}"


def is_failure(fault: Fault, name: str, changed: frozenset[str], start: int) -> bool:
    """What the list of expected results says about a setup in which these settings are changed."""
    values = {n: fault.differences[n][start ^ (n in changed)] for n in fault.matters}
    (row,) = [row for row in fault.expected if row.when == values]
    failing = load_case(DEVELOPMENT / name / "case").setups["failing"].response
    return (row.status, row.code) == (failing.status, failing.body["code"])


def is_good(fault: Fault, changed: frozenset[str], start: int) -> bool:
    values = {n: fault.differences[n][start ^ (n in changed)] for n in fault.matters}
    (row,) = [row for row in fault.expected if row.when == values]
    return not row.code


def test_there_are_two_cases_of_each_kind():
    kinds = Counter(answer_to(name)["kind"] for name in NAMES)
    assert kinds == dict.fromkeys(KINDS, 2)
    assert sorted(file.stem for file in ANSWERS.iterdir()) == NAMES


@every_case
def test_the_answer_lists_every_smallest_cause_and_repair(name):
    fault, answer = load_fault(DEVELOPMENT / name / "fault.toml"), answer_to(name)
    case = load_case(DEVELOPMENT / name / "case")
    can_change = [n for n in fault.matters if not n.startswith("hidden.")]
    sets = [
        frozenset(chosen)
        for size in range(1, len(can_change) + 1)
        for chosen in itertools.combinations(can_change, size)
    ]
    works = {
        "causes": [each for each in sets if is_failure(fault, name, each, 0)],
        "repairs": [each for each in sets if is_good(fault, each, 1)],
    }
    both = [each for each in works["causes"] if each in works["repairs"]]
    for wanted, found in works.items():
        listed = [frozenset(each) for each in answer[wanted]]
        smallest = [each for each in found if not any(other < each for other in found)]
        as_paths = {each: frozenset(path_of(n, case) for n in each) for each in sets}
        assert {as_paths[each] for each in smallest} <= set(listed)
        # A larger one is listed only if it does both, such as all independent causes together.
        assert set(listed) <= {as_paths[each] for each in [*smallest, *both]}
    testable = {change.path for change in case.rules.changes}
    can_be_proven = any(set(cause) <= testable for cause in answer["causes"])
    assert answer["can_be_proven"] == can_be_proven


@every_case
def test_the_case_folder_shows_the_same_differences_as_the_fault(name):
    fault = load_fault(DEVELOPMENT / name / "fault.toml")
    case = load_case(DEVELOPMENT / name / "case")
    shown = {n: values for n, values in fault.differences.items() if not n.startswith("hidden.")}
    assert {each.path: (each.working, each.failing) for each in compare_setups(case)} == {
        path_of(n, case): tuple(MISSING if value == LEFT_OUT else value for value in values)
        for n, values in shown.items()
    }
    customers = (fault.customers.working.id, fault.customers.failing.id)
    assert tuple(target.customer for target in case.rules.targets.values()) == customers
    assert case.setups["working"].response.status in (200, 201)
    reply = case.setups["failing"].response
    errors = {(rule.status, rule.code, rule.message) for rule in fault.rules}
    assert (reply.status, reply.body["code"], reply.body["message"]) in errors
    assert warnings_about(case, compare_setups(case)) == []


@every_case
def test_the_case_folder_does_not_give_the_answer_away(name):
    """A person must also read the logs and documents. This finds only the obvious mistakes."""
    folder = DEVELOPMENT / name
    assert {file.name for file in folder.iterdir()} == {"case", "fault.toml"}
    assert {file.name for file in (folder / "case").iterdir()} <= {
        *("case.toml", "working.json", "failing.json", "logs", "docs")
    }
    texts = [file.read_text("utf-8") for file in folder.glob("case/*.*")]
    evidence = list(read_evidence(folder / "case"))
    assert evidence, "without a log or a document, there is nothing to read"
    everything = "\n".join([*texts, *(text for _, text in evidence)])
    comment = (folder / "fault.toml").read_text("utf-8").splitlines()[0]
    words = (
        r"\b(faults?|answers?|root cause|because of|practice_api|evaluation|misleading|hidden)\b"
    )
    assert re.findall(words, everything, re.IGNORECASE) == ["because of"] * (name == "case-013")
    assert "#" not in "".join(texts)  # no comments in case.toml
    assert comment.partition(": ")[2] not in everything
    for hidden in [n for n in load_fault(folder / "fault.toml").differences if "hidden." in n]:
        assert hidden.partition(".")[2] not in everything


def user_of(case: Case, api: PracticeApi):
    """Says yes to everything, and makes each manual change that whodiffit asks for."""
    orders = {}
    for change in case.rules.changes:
        if isinstance(change, ManualChange):
            key = change.path.rpartition("/")[2]
            customer = case.rules.targets[change.setup].customer
            for text in (change.what_to_do, change.how_to_undo):
                orders[text] = (customer, key, text.rstrip(".").rpartition(" ")[2])

    def answer(question: str) -> bool:
        (order,) = [order for text, order in orders.items() if text in question]
        api.change_setting(*order)
        return True

    return answer


class Clock:
    """Waiting takes no time in the test, but whodiffit sees that it has passed."""

    waited = 0.0

    def sleep(self, seconds: float) -> None:
        self.waited += seconds

    def elapsed(self) -> float:
        return elapsed() + self.waited

    def now(self) -> float:
        return time.time() + self.waited


@contextmanager
def started_with_the_practice_api(tmp_path: Path, name: str, **options):
    """The case, its database and its practice API, just before the first request."""
    fault = load_fault(DEVELOPMENT / name / "fault.toml")
    folder, clock = tmp_path / "case", Clock()
    shutil.copytree(DEVELOPMENT / name / "case", folder)
    tokens = {
        "CUSTOMER_A_TOKEN": fault.customers.working.token,
        "CUSTOMER_B_TOKEN": fault.customers.failing.token,
    }
    with (
        PracticeApi(DEVELOPMENT / name / "fault.toml", tmp_path / "requests.jsonl") as api,
        open_database() as database,
    ):
        rules = folder / "case.toml"
        rules.write_text(rules.read_text("utf-8").replace("http://127.0.0.1:8000", api.address))
        case = load_case(folder)
        started = start_case(
            case,
            database,
            tokens,
            lambda question: True,
            clock=clock.elapsed,
            now=clock.now,
            sleep=clock.sleep,
            **options,
        )
        started.changes._ask = user_of(case, api)
        yield started, database, api


@every_case
def test_f4_the_search_without_ai_gives_the_expected_label(tmp_path, name):
    answer, fault = answer_to(name), load_fault(DEVELOPMENT / name / "fault.toml")
    with started_with_the_practice_api(tmp_path, name) as (started, database, api):
        investigate(started, database, lambda text: None)
        content = json.loads(database.select("reports")[0]["content_json"].text)
        assert {change["state"] for change in database.select("changes")} == {"restored"}
        assert content["requests"]["used"] == len(api.requests())
    case = started.case
    assert (content["case"]["state"], content["case"]["stop_reason"]) == ("finished", None)
    paths = {each["number"]: each["path"] for each in content["differences"]}
    found = [{paths[number] for number in cause["differences"]} for cause in verified(content)]
    for each in found:  # by the rule of the fault, not only by the answer file
        changed = frozenset(n for n in fault.matters if path_of(n, case) in each)
        assert is_failure(fault, name, changed, 0) and is_good(fault, changed, 1)
    if answer["can_be_proven"]:
        assert found[0] in map(set, answer["causes"]) and found[0] in map(set, answer["repairs"])
    else:
        assert found == []


def test_f1_the_agent_finishes_a_case_and_drops_a_misleading_first_idea(tmp_path):
    """The log points to the region. The page size is the cause."""
    known: dict[str, str] = {}

    def follows_the_log() -> Reply:
        for item in model.was_told(1)[0]["items"]:
            known[item.get("path", "")] = item.get("id", "")
        (quote, *_) = model.was_told()[0]["quotes"]
        region = known["/settings/region"]
        return asks(suggest(region, quotes=[quote["id"]], why="The log names the region."))

    def changes_its_mind() -> Reply:
        (result,) = model.was_told()
        shown = {test["kind"]: test["result"] for test in result["tests_run"]}
        assert (result["label"], shown) == ("Unconfirmed", {"repair": "unclear", "break": "pass"})
        # Moving the region back gives another error, and the agent is told which.
        assert '["version_not_available"]' in [each["error_code"] for each in result["replies"]]
        return asks(suggest(known["/request/query/page_size"], why="The region is not it."))

    def tests_it() -> Reply:
        return asks(test_of(model.was_told()[0]["cause"]))

    model = ScriptedModel(
        asks(COMPARE), asks(look_in("logs", "region")), follows_the_log, tests_it,
        changes_its_mind, tests_it, says("The page size is the cause. The region is not."),
    )  # fmt: skip
    with started_with_the_practice_api(tmp_path, "case-012", mode="ai") as (started, database, api):
        investigate(started, database, lambda text: None, lambda question: True, model)
        content = json.loads(database.select("reports")[0]["content_json"].text)
        assert {change["state"] for change in database.select("changes")} == {"restored"}
        assert content["requests"]["used"] == len(api.requests())
        steps = [row["kind"] for row in database.select("steps")]
    assert [cause["label"] for cause in content["causes"]] == ["Unconfirmed", "Verified"]
    assert content["causes"][0]["quotes"][0]["file"].startswith("logs/")
    assert content["ai"]["note"] == "The page size is the cause. The region is not."
    assert steps == ["start", *["reply", "result"] * 6, "reply"]
