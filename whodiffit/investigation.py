"""Runs the steps in docs/ARCHITECTURE.md section 4. The caller holds the lock."""

import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from whodiffit.agent.loop import COST_TOO_HIGH, Loop, Model, check_fixed_text
from whodiffit.agent.provider import HOST, KEY_NAME, PORT, CannotUseModel, Haiku
from whodiffit.agent.tools import Tools
from whodiffit.case import ROLES, Case, Role, read_evidence
from whodiffit.compare import (
    MISSING,
    Difference,
    Found,
    compare_setups,
    fields_of,
    make_units,
)
from whodiffit.db import Database
from whodiffit.limits import Limits, elapsed
from whodiffit.past_cases import PastCases, matching_cases
from whodiffit.reader import save_sources
from whodiffit.redact import SHORTEST_CREDENTIAL, Hidden, Hider, hidden_by_kind
from whodiffit.report import difference_lines, save_report
from whodiffit.runner.changes import AskText, Changes, nobody
from whodiffit.runner.checks import check_last_responses
from whodiffit.runner.guard import (
    Access,
    Approvals,
    Ask,
    AskSecret,
    Declined,
    Refused,
    approve_targets,
    check_plans,
    fingerprint,
    no_secret,
    open_access,
    plan_of,
    refuse_blocked,
    templates_of,
)
from whodiffit.runner.http import ApprovedNetwork, Lookup, Sender, look_up
from whodiffit.runner.repeats import RULES
from whodiffit.runner.runner import CaseStopped, Runner
from whodiffit.runner.search import Search, in_priority

type Show = Callable[[str], None]


@dataclass
class Started:
    """A case that was approved and saved. Its first request can now be sent."""

    case: Case
    case_id: int
    differences: list[Difference]
    plans: dict[Role, dict[str, Any]]
    setup_ids: dict[Role, int]
    difference_ids: dict[str, int]
    access: Access
    approvals: Approvals
    limits: Limits
    sender: Sender
    changes: Changes
    runner: Runner


def ai_model(environment: Mapping[str, str], database: Database, lookup: Lookup = look_up) -> Haiku:
    """The AI model. This sends nothing yet. `CannotUseModel` says why it cannot be used."""

    def only_the_provider(host: str, port: int) -> list[str]:
        if (host, port) != (HOST, PORT):
            raise Refused("This is not the address of the AI provider.")
        return lookup(host, port)

    def network(deadline: float) -> ApprovedNetwork:
        return ApprovedNetwork("public", only_the_provider, deadline)

    model = Haiku(environment.get(KEY_NAME, ""), network)
    check_cost_rule(model, database)
    return model


def check_cost_rule(model: Model, database: Database) -> None:
    """Refuse a model that once cost more than was worked out, until its rule is corrected."""

    def rule(provider: Any, name: Any, settings: Any) -> tuple[Any, ...]:
        return provider, name, settings.get("prices_checked")

    used = rule(model.provider, model.name, model.settings)
    for row in database.select("steps", kind="reply"):
        if row["content_json"] is None:
            continue
        if json.loads(row["content_json"].text).get("problem") != COST_TOO_HIGH:
            continue
        for start in database.select("steps", case_id=row["case_id"], kind="start"):
            saved = json.loads(start["content_json"].text)
            if rule(saved["provider"], saved["model"], saved["settings"]) == used:
                raise CannotUseModel(
                    f"In case {row['case_id']}, a call of the AI model {model.name} cost more than "
                    "the highest cost that was worked out for it. So this model is not used until "
                    "the reason is known and its prices are corrected."
                )


def check_evidence(case: Case) -> None:
    """A log or document that cannot be used must be found before anything is sent."""
    for _ in read_evidence(case.folder):
        pass


def start_case(
    case: Case,
    database: Database,
    environment: Mapping[str, str],
    ask: Ask,
    ask_text: AskText = nobody,
    show: Show = lambda text: None,
    mode: Literal["ai", "no-ai"] = "no-ai",
    lookup: Lookup = look_up,
    clock: Callable[[], float] = elapsed,
    now: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
    ask_secret: AskSecret = no_secret,
    ai_key: str | None = None,
) -> Started:
    """Everything before the first request. It stops if a target is blocked or the user says no."""
    check_evidence(case)
    differences = compare_setups(case)

    def current_plan(role: Role) -> dict[str, Any]:
        return plan_of(case, differences, role)

    plans = {role: current_plan(role) for role in ROLES}
    refuse_blocked(database, plans.values())

    # If the user says no, this row and the answer are all that is saved.
    case_id = database.insert("cases", state="refused", mode=mode, started_at=now())
    approvals = Approvals(database, case_id, ask)
    try:
        access = open_access(case, database, approvals, environment, ask_secret, {KEY_NAME: ai_key})
        check_last_responses(case, access.hider)
        show(shown_differences(case, differences, access.hider))
        if not case.is_same_operation() and not ask(both_requests(case, access.hider)):
            raise Declined("You did not confirm this, so nothing was sent.")
        approve_targets(plans, access, approvals)
    except BaseException:  # also Ctrl-C, because no answer means no
        approvals.forget()
        raise

    setup_ids, difference_ids = save_case(database, case_id, case, plans, differences, access.hider)
    limits = Limits(database, case_id, case.rules.limits.values(), clock)
    timeout = case.rules.request_timeout_seconds
    sender = Sender(approvals, current_plan, access, database, limits, timeout, lookup)
    changes = Changes(
        case,
        plans,
        setup_ids,
        difference_ids,
        sender,
        database,
        limits,
        access,
        ask,
        ask_text,
        clock,
        now,
        sleep,
    )
    runner = Runner(
        case,
        case_id,
        differences,
        plans,
        setup_ids,
        difference_ids,
        access,
        approvals,
        limits,
        sender,
        changes,
        database,
        now,
        sleep,
        ask_secret,
    )
    return Started(
        case,
        case_id,
        differences,
        plans,
        setup_ids,
        difference_ids,
        access,
        approvals,
        limits,
        sender,
        changes,
        runner,
    )


def check_case(
    case: Case,
    database: Database,
    environment: Mapping[str, str],
    ask: Ask,
    show: Show,
    ask_secret: AskSecret = no_secret,
    ai_key: str | None = None,
) -> None:
    """`whodiffit check`. It sends nothing. `database` is one that keeps nothing."""
    check_evidence(case)
    differences = compare_setups(case)
    plans = {role: plan_of(case, differences, role) for role in ROLES}
    case_id = database.insert("cases", state="refused", started_at=time.time())
    try:
        approvals = Approvals(database, case_id, ask)
        access = open_access(case, database, approvals, environment, ask_secret, {KEY_NAME: ai_key})
    except Declined:
        show(
            "Without the credentials, a secret in the case could not be hidden. So these are only "
            "the names of the differences:\n"
        )
        hider = database.hider = Hider(case.known_values({}))
        lines = []
        for each in differences:
            parent = each.path.rpartition("/")[0]
            is_item = parent in case.rules.unordered  # then its name is its value
            name = json.dumps(hider.hide(parent if is_item else each.path).text)
            lines.append(f"  {name}{' (items of this list)' if is_item else ''}")
        show("\n".join(dict.fromkeys(lines)))
        return
    check_last_responses(case, access.hider)
    check_plans(plans, access)
    show(shown_differences(case, differences, access.hider))
    for plan in plans.values():
        show(f"\n{templates_of(plan, access.hider)}")
    show("")
    for warning in warnings_about(case, differences):
        show(f"Warning: {warning}")
    show("The case can be used. Nothing was sent, and nothing was saved.")


def shown_differences(case: Case, differences: list[Difference], hider: Hider) -> str:
    """The differences, and which of them always change together."""
    numbers = {each.path: number for number, each in enumerate(differences, start=1)}
    listed = []
    for each in differences:
        values = {
            role: None
            if value is MISSING
            else hider.hide_json(value, fields_of(each.path, case.rules.unordered)).text
            for role, value in (("working", each.working), ("failing", each.failing))
        }
        listed.append(
            {
                "number": numbers[each.path],
                "path": hider.hide(each.path).text,
                "change_in_working": each.type_in_working,
                "change_in_failing": each.type_in_failing,
                "changes_every_run": each.changes_every_run,
            }
            | values
        )
    lines = ["\nThe differences between the two setups:\n", *difference_lines(listed)]
    for unit in make_units(differences, case.rules.groups):
        if len(unit.differences) > 1:
            group = " and ".join(str(numbers[each.path]) for each in unit.differences)
            lines.append(f"\nDifferences {group} always change together, in this order.")
    return "\n".join(lines)


def both_requests(case: Case, hider: Hider) -> str:
    lines = ["The requests of the two setups do not look like the same operation:", ""]
    for role in ROLES:
        request = case.setups[role].request
        lines.append(f"  {role}: {request.method} {json.dumps(hider.hide_path(request.path).text)}")
    return "\n".join([*lines, "", "Should they do the same thing?"])


def warnings_about(case: Case, differences: list[Difference]) -> list[str]:
    warnings = []
    paths = {each.path for each in differences}
    on_the_server = {
        each.path for each in case.rules.changes if each.kind == "server" and each.path in paths
    }
    wanted = 250 + 40 * len(on_the_server)  # docs/TEST_ENGINE.md section 9
    if case.rules.limits.requests < wanted:
        warnings.append(
            f"the limit of {case.rules.limits.requests} requests is low. With "
            f"{len(on_the_server)} settings that are changed on the server, at least {wanted} are "
            "better. Otherwise the search may stop before it finds the cause."
        )
    listed = list(case.rules.hidden_values)
    for target in case.rules.targets.values():
        listed += [target.customer, *target.resources.values()]
    if any(value and len(value) < SHORTEST_CREDENTIAL for value in listed):
        warnings.append(
            f"a customer ID, a resource ID or a value in `hidden_values` has fewer than "
            f"{SHORTEST_CREDENTIAL} characters. It is hidden only in its own field, and not inside "
            "other text."
        )
    if not case.is_same_operation():
        warnings.append(
            "the requests of the two setups do not look like the same operation. You will be "
            "asked to confirm that they are."
        )
    return warnings


def save_case(
    database: Database,
    case_id: int,
    case: Case,
    plans: dict[Role, dict[str, Any]],
    differences: list[Difference],
    hider: Hider,
) -> tuple[dict[Role, int], dict[str, int]]:
    """Save what is tested, with its secrets hidden. Returns the rows of setups and differences."""

    def saved(path: str, value: Found) -> Hidden | None:
        return (
            None
            if value is MISSING
            else hider.hide_json(value, fields_of(path, case.rules.unordered))
        )

    rules = case.rules
    # `hidden_values` is left out, because one that is short would be saved as it is.
    saved_rules = json.loads(rules.model_dump_json(by_alias=True, exclude={"hidden_values"}))
    saved_rules["repeat_rules"] = RULES
    must_have: dict[str, Any] = dict(rules.failure_check.body)
    if rules.failure_check.exists:
        must_have["exists"] = sorted(rules.failure_check.exists)
    with database.transaction():
        database.update(
            "cases",
            case_id,
            state="running",
            name=hider.hide(rules.name),
            api=hider.hide(rules.api),
            endpoint=hider.hide(rules.endpoint),
            failure_status=rules.failure_check.status,
            # What the reply must have, such as `{"/code": "access_denied"}`. A place starts with a
            # `/`, so `exists` is never one.
            failure_code=hider.hide_json(json.loads(json.dumps(must_have, sort_keys=True))),
            rules_json=hider.hide_json(saved_rules),
        )
        setup_ids = {
            role: database.insert(
                "setups",
                case_id=case_id,
                role=role,
                target=json.dumps(fingerprint(database.key, plans[role])),
                content_json=hider.hide_json(case.setups[role].model_dump(exclude_unset=True)),
            )
            for role in ROLES
        }
        difference_ids = {
            each.path: database.insert(
                "differences",
                case_id=case_id,
                path=hider.hide(each.path),
                working_value=saved(each.path, each.working),
                failing_value=saved(each.path, each.failing),
                change_type_in_working=each.type_in_working,
                change_type_in_failing=each.type_in_failing,
                changes_every_run=int(each.changes_every_run),
            )
            for each in differences
        }
    return setup_ids, difference_ids


def investigate(
    started: Started,
    database: Database,
    show: Show,
    ask: Ask | None = None,
    model: Model | None = None,
) -> None:
    """Everything from the first request to the saved report. Without `model`, it uses no AI."""
    case_id, runner = started.case_id, started.runner
    show(f"This is case {case_id}. First, both setups must give their expected results.")
    try:
        if model is not None:
            check_fixed_text(model, started.access.hider)
        runner.check_start()
        show("They do.")
        tools = None
        if model is not None and ask is not None:
            tools = tools_with_consent(started, database, show, ask, model)
        if tools is not None:
            show("Now the AI agent looks for the cause. This can take a while.")
            Loop(tools, model, started.limits, database, case_id, runner.wait).run()
        else:
            show("Now whodiffit searches for the cause. This can take a while.")
            files = read_evidence(started.case.folder)
            logs = [text for name, text in files if name.startswith("logs/")]
            found = Search(runner, database, in_priority(started.case, runner.units, logs)).run()
            if found.stopped is None:
                runner.finish()
    except CaseStopped:
        pass  # the runner saved why
    except BaseException as problem:  # such as Ctrl-C. Everything was undone, or it is blocked.
        runner.give_up(problem)
        save_report(database, case_id)
        raise
    save_report(database, case_id)


# --- What the AI provider may see (docs/SECURITY.md section 6)


def tools_with_consent(
    started: Started, database: Database, show: Show, ask: Ask, model: Model
) -> Tools | None:
    """The tools of the agent, with only the data that the user allows.

    None if the agent cannot work without what was refused, and the user wants the search without
    AI instead.
    """
    case, hider, case_id = started.case, started.access.hider, started.case_id
    sources = [
        (hider.hide(name), hider.hide_lines(text), len(text.encode()))
        for name, text in read_evidence(case.folder)
    ]
    texts = texts_to_send(database, case_id) | {name.text: text.text for name, text, _ in sources}
    counts = hidden_by_kind(texts.values())
    show(
        f"\nThe AI agent uses the model {model.name} of {model.provider}. Nothing was sent to it "
        f"yet.\nWhat this provider does with data: {model.data_terms}\n\nSecrets are replaced by "
        "names, such as [CUSTOMER_A_ID], before anything is sent. Hidden in your files: "
        + ", ".join(f"{count} {kind}" for kind, count in counts.items())
        + ". No tool can find every secret.\nReplies that the API gives in later tests cannot be "
        "shown now, because they do not exist yet. Their secrets are hidden in the same way."
    )
    if ask("Do you want to read the exact text that could be sent from your files?"):
        for name, text in texts.items():
            show(f"\n--- {on_one_line(name)}\n{text}")

    def approves(question: str, data: str, **more: Any) -> bool:
        scope = {"provider": model.provider, "model": model.name, "data": data} | more
        try:
            started.approvals.request("ai_data", {}, question, scope=hider.hide_json(scope))
        except Declined:
            return False
        return True

    def allows(data: str, files: Sequence[tuple[Hidden, int]] = (), **more: Any) -> bool:
        listed = "".join(f"\n  {on_one_line(name.text)} ({size:,} bytes)" for name, size in files)
        question = f"\nMay this be sent to {model.provider}: {data}?{listed}"
        return approves(question, data, files=[name for name, _ in files], **more)

    setup_files = [
        (Hidden(f"{role}.json"), (case.folder / f"{role}.json").stat().st_size) for role in ROLES
    ]
    if not (
        allows("both setups, their differences, and what counts as the failure", setup_files)
        and allows("the test results and the new replies of the API in this case")
    ):
        if not ask("The AI agent cannot work without this. Search without AI instead?"):
            started.runner.stop("The AI agent did not get the data that it needs.")
        database.update("cases", case_id, mode="no-ai")
        return None
    allowed = []
    for folder, data in (("logs", "these log files"), ("docs", "these documents")):
        found = [each for each in sources if each[0].text.startswith(f"{folder}/")]
        if found and allows(data, [(name, size) for name, _, size in found]):
            allowed += found
    save_sources(database, case_id, [(name, text) for name, text, _ in allowed])
    found, count = matching_cases(database, case_id, hider)
    past_cases = None
    if found and approves(
        f"\nYou have {count} finished cases with the same API and the same failure. They can hold "
        "data of another customer, so the AI agent does not get them. Do you want to look at the "
        "newest ones, and choose which of them it may get?",
        "past cases",
    ):
        listed = [
            f'  {n}. "{on_one_line(each.name)}", {each.date}' for n, each in enumerate(found, 1)
        ]
        show("\n".join(["\nThe newest matching cases, at most five:", *listed]))
        chosen = []
        for number, each in enumerate(found, start=1):
            if ask(f"Do you want to read all that could be sent of past case {number}?"):
                show(json.dumps(each.content, indent=2, ensure_ascii=False))
            if allows(f"past case {number}", past_case=each.id):
                chosen.append(each)
        if chosen:
            past_cases = PastCases(chosen, count - len(chosen))
    return Tools(started, database, files=[name for name, _, _ in allowed], past_cases=past_cases)


def on_one_line(name: str) -> str:
    """A file name can contain a line break, and could then look like a line of the program."""
    return name.replace("\n", r"\u{a}")


def texts_to_send(database: Database, case_id: int) -> dict[str, str]:
    """What the agent can see of the case itself, as it was saved: with its secrets hidden."""
    (case,) = database.select("cases", id=case_id)
    names = {name: case[name].text for name in ("api", "endpoint")}
    checks = {"failure": json.loads(case["rules_json"].text)["failure"]}
    setups = {
        f"{setup['role']}.json": json.loads(setup["content_json"].text)
        for setup in database.select("setups", case_id=case_id)
    }
    return {
        name: json.dumps(content, indent=2, ensure_ascii=False)
        for name, content in ({"case.toml": names | checks} | setups).items()
    }
