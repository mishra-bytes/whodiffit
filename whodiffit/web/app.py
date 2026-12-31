"""The read-only local web page (docs/ARCHITECTURE.md section 14, docs/SECURITY.md section 8).

It only shows what is saved, and never works out a label or a result. docs/DESIGN.md says what each
page looks like.
"""

import json
import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import suppress
from datetime import UTC, datetime
from importlib.resources import files
from typing import Annotated, Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi import Path as InAddress
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, Response
from jinja2 import Environment, PackageLoader, StrictUndefined
from markupsafe import Markup

from whodiffit.cli import printable
from whodiffit.db import CannotStart, Database, open_to_read
from whodiffit.redact import Hidden, SecretFound, check_saved, without_secrets
from whodiffit.report import LABELS, content_of, shown_report
from whodiffit.runner.proof import HOPED
from whodiffit.web.saved import Saved
from whodiffit.web.sections import page_of
from whodiffit.web.state import STATUSES, lines_of

MOST = 2**63 - 1  # the largest number of a row
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}
STATIC = {
    "app.css": "text/css",
    "app.js": "text/javascript",
    "page.css": "text/css",
    "page.js": "text/javascript",
}

type CaseNumber = Annotated[int, InAddress(ge=1, le=MOST)]
type StepNumber = Annotated[int, Query(ge=0, le=MOST)]


def as_shown(value: Any) -> Any:
    """Control characters and invisible ones cannot act, as in the terminal."""
    if isinstance(value, dict):
        return {name: as_shown(each) for name, each in value.items()}
    if isinstance(value, list):
        return [as_shown(each) for each in value]
    return value if isinstance(value, Markup) or not isinstance(value, str) else printable(value)


templates = Environment(
    loader=PackageLoader("whodiffit.web"),
    autoescape=True,  # by default, Jinja escapes only some types of files
    undefined=StrictUndefined,
    finalize=as_shown,
    trim_blocks=True,
    lstrip_blocks=True,
)


# --- What is shown


def cases_of(database: Database | None) -> list[dict[str, Any]]:
    """Every case, the newest first."""
    if database is None:
        return []
    return [
        {name: row[name] for name in ("id", "mode", "state", "started_at", "finished_at")}
        | {"stop_reason": checked(row["stop_reason"])}
        | {
            name: None if row[name] is None else without_secrets(row[name].text)
            for name in ("name", "api", "endpoint")
        }
        | {"result": best_label(database.select("causes", case_id=row["id"]))}
        for row in reversed(database.select("cases"))
    ]


def checked(reason: str | None) -> str | None:
    """Our own words, but somebody could have changed the database."""
    return None if reason is None else without_secrets(reason)


def best_label(causes: list[dict[str, Any]]) -> str | None:
    found = {cause["label"] for cause in causes}
    return next((label for label in LABELS if label in found), None)


def case_of(database: Database | None, case_id: int) -> dict[str, Any]:
    """The line of the list. 404 if there is no such case."""
    for case in cases_of(database):
        if case["id"] == case_id:
            return case
    raise HTTPException(404)


def saved_content(database: Database, case: dict[str, Any]) -> dict[str, Any] | None:
    """Its differences, causes and tests. None if it was refused before anything was saved."""
    if case["state"] == "refused":
        return None
    content = content_of(database, case["id"])
    text = json.dumps(content, default=lambda hidden: hidden.text)
    return json.loads(check_saved(Hidden(text)))  # somebody could have changed the database


def shown_case(database: Database, case_id: int, content: dict[str, Any]) -> dict[str, Any]:
    (row,) = database.select("cases", id=case_id)
    has_report = bool(database.select("reports", case_id=case_id))
    return page_of(Saved(database, row, content), has_report)


def report_of(database: Database, case_id: int) -> str | None:
    """Word for word what `whodiffit report` shows."""
    rows = database.select("reports", case_id=case_id)
    return shown_report(rows[0]["markdown"]) if rows else None


def causes_of(content: dict[str, Any]) -> list[dict[str, Any]]:
    """Each cause with its settings and the results of its four tests."""
    paths = {each["number"]: each["path"] for each in content["differences"]}
    return [
        {
            "id": cause["id"],
            "label": cause["label"],
            "reason": cause["reason"],
            "settings": [paths[number] for number in cause["differences"]],
            "proof": [
                field_of(content["tests"], cause["id"], kind, number)
                for number in (1, 2)
                for kind in HOPED
            ],
        }
        for cause in content["causes"]
    ]


def field_of(tests: list[dict[str, Any]], cause_id: int, kind: str, number: int) -> dict[str, str]:
    """One field of the proof strip (docs/DESIGN.md section 3)."""
    name = f"{kind.capitalize()} {number}"
    wanted = (cause_id, kind, number)
    test = next((t for t in tests if (t["cause"], t["kind"], t["round"]) == wanted), None)
    if test is None:
        return {"name": name, "result": "not run", "is": "missing"}
    if test["state"] != "finished":
        is_running = test["state"] == "running"
        return {
            "name": name,
            "result": "running" if is_running else "not finished",
            "is": "missing",
        }
    if not test["is_valid"]:
        return {"name": name, "result": "not valid", "is": "missing"}
    is_hoped = test["result"] == HOPED[kind]
    return {"name": name, "result": test["result"], "is": "needed" if is_hoped else "other"}


def steps_of(database: Database, case: dict[str, Any], after: int = 0) -> list[dict[str, Any]]:
    """What the agent did. A call that can still get its answer is not listed yet."""
    steps, is_over = [], bool(database.select("reports", case_id=case["id"]))
    for row in database.select("steps", case_id=case["id"]):
        if row["content_json"] is None and not is_over:
            break
        if row["number"] > after:
            steps.append({"number": row["number"]} | step_of(row))
    return steps


def step_of(row: dict[str, Any]) -> dict[str, str]:
    """A title in our own words, the names of the tools, and the whole content as text."""
    if row["content_json"] is None:
        return {"title": "The program ended before the AI model answered", "tools": "", "text": ""}
    content = json.loads(check_saved(row["content_json"]))
    parts = content.get("calls") or content.get("answers") or []
    tools = ", ".join(str(part["tool"]) for part in parts)
    if row["kind"] == "start":
        title = "whodiffit gave the case to the AI agent"
    elif row["kind"] == "result":
        title = "whodiffit answered" if tools else "whodiffit sent a message"
    elif "problem" in content:
        title = "The AI model gave no answer that could be used"
    elif content["is_closing_note"]:
        title = "The AI agent wrote its closing note"
    else:
        title = "The AI agent asked for a tool" if tools else "The AI agent wrote a message"
    text = json.dumps(content, indent=2, ensure_ascii=False)
    return {"title": title, "tools": printable(tools), "text": printable(text)}


# --- The report as parts of a page

CODE = re.compile(r"(`{3,})text")


def parts_of(markdown: str) -> Iterator[dict[str, Any]]:
    """The parts of our own report. Text of a case is only ever in a code block."""
    lines = iter(markdown.split("\n"))
    for line in lines:
        if fence := CODE.fullmatch(line):
            inside = []
            for each in lines:
                if each == fence[1]:
                    break
                inside.append(each)
            yield {"kind": "code", "text": "\n".join(inside)}
        elif line.startswith("#"):
            marks, _, text = line.partition(" ")
            yield {"kind": "heading", "level": len(marks) + 1, "text": text}
        elif line:
            block = [line]
            for each in lines:
                if not each:
                    break
                block.append(each)
            yield part_of(block)


def part_of(lines: list[str]) -> dict[str, Any]:
    if lines[0].startswith("| "):
        names, _, *rows = [line.strip("| ").split(" | ") for line in lines]
        return {"kind": "table", "names": names, "rows": [list(map(words_of, r)) for r in rows]}
    if lines[0].startswith("- "):
        return {"kind": "list", "items": [words_of(line.removeprefix("- ")) for line in lines]}
    return {"kind": "text", "words": words_of("\n".join(lines))}


def words_of(text: str) -> list[tuple[str, str]]:
    """Pieces that are `strong`, `code` or plain text."""
    pieces = []
    for piece in re.split(r"(\*\*.+?\*\*|`[^`]+`)", text):
        if piece.startswith("**"):
            pieces.append(("strong", piece.strip("*")))
        elif piece.startswith("`"):
            pieces.append(("code", piece.strip("`")))
        elif piece:
            pieces.append(("text", piece))
    return pieces


def moment(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%d %H:%M UTC")


def state_name(state: str) -> str:
    """A case is saved as `refused` until the user has answered every question with yes."""
    return "not started" if state == "refused" else state


templates.filters |= {"moment": moment, "state_name": state_name}


# --- The pages


def page(name: str, status: int = 200, **values: Any) -> HTMLResponse:
    return HTMLResponse(templates.get_template(name).render(values), status)


def as_json(content: Any, status: int = 200) -> Response:
    return Response(json.dumps(as_shown(content)), status, media_type="application/json")


def message(request: Request, status: int, text: str) -> Response:
    if request.url.path.startswith("/api/"):
        return as_json({"error": text}, status)
    if status != 404:
        return page(
            "blank.html", status, title="This page cannot be shown", text=text, is_home=False
        )
    text += " The address may be wrong, or the case may be in another database."
    return page("blank.html", status, title="This page does not exist", text=text, is_home=False)


def make_pages() -> FastAPI:
    # Its own pages load code from another site.
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/")
    def list_of_cases() -> Response:
        with open_to_read() as database:
            if lines := lines_of(database):
                return page("home.html", cases=lines, statuses=STATUSES)
        return page(
            "blank.html",
            title="No cases yet",
            text="Give whodiffit one setup that works and one that fails. It finds out which "
            "difference causes the failure.",
            is_home=True,
        )

    @app.get("/cases/{case_id}")
    def one_case(case_id: CaseNumber) -> Response:
        with open_to_read() as database:
            case = case_of(database, case_id)
            content = saved_content(database, case)
            report = report_of(database, case_id)
            return page(
                "case.html",
                case=case,
                causes=causes_of(content) if content else [],
                tests=content["tests"] if content else [],
                report=None if report is None else list(parts_of(report))[1:],  # without its title
                steps=steps_of(database, case),
            )

    @app.get("/api/cases")
    def all_cases() -> Response:
        with open_to_read() as database:
            return as_json(cases_of(database))

    @app.get("/api/cases/{case_id}")
    def case_as_json(case_id: CaseNumber) -> Response:
        with open_to_read() as database:
            case = case_of(database, case_id)
            found = saved_content(database, case)
            content = found or {"differences": [], "tests": []}
            return as_json(
                case
                | {name: content[name] for name in ("differences", "tests")}
                | {
                    "causes": causes_of(content) if "causes" in content else [],
                    "page": shown_case(database, case_id, found) if found else None,
                    "has_report": report_of(database, case_id) is not None,
                }
            )

    @app.get("/api/cases/{case_id}/steps")
    def new_steps(case_id: CaseNumber, after: StepNumber = 0) -> Response:
        with open_to_read() as database:
            return as_json(steps_of(database, case_of(database, case_id), after))

    @app.get("/api/cases/{case_id}/report")
    def report_as_json(case_id: CaseNumber) -> Response:
        with open_to_read() as database:
            case_of(database, case_id)
            return as_json({"markdown": report_of(database, case_id)})

    @app.get("/static/{name}")
    def static(name: str) -> Response:
        if name not in STATIC:
            raise HTTPException(404)
        return Response(
            files(__package__).joinpath("static", name).read_bytes(), 200, None, STATIC[name]
        )

    @app.exception_handler(HTTPException)
    @app.exception_handler(404)
    @app.exception_handler(RequestValidationError)
    def not_found(request: Request, _: Exception) -> Response:
        return message(
            request,
            404,
            "There is no such page or case.",
        )

    @app.exception_handler(CannotStart)
    @app.exception_handler(SecretFound)
    def refused(request: Request, problem: Exception) -> Response:
        return message(request, 500, str(problem))  # our own words, without a value

    @app.exception_handler(sqlite3.Error)
    def not_readable(request: Request, _: Exception) -> Response:
        text = "The database cannot be read. Run a whodiffit command in the terminal to see why."
        return message(request, 500, text)

    return app


class LocalOnly:
    """Around everything else: each request is checked first, and each reply gets the headers."""

    def __init__(self, app: Any):
        self._app = app

    async def __call__(self, scope: dict[str, Any], receive: Callable, send: Callable) -> None:
        is_started = False

        async def send_with_headers(message: dict[str, Any]) -> None:
            nonlocal is_started
            if message["type"] == "http.response.start":
                is_started = True
                added = [(name.lower().encode(), value.encode()) for name, value in HEADERS.items()]
                message["headers"] = [*message.get("headers", []), *added]
            await send(message)

        if scope["type"] != "http":
            return
        port = scope["server"][1]  # where the request really arrived, not what it says
        own = {f"127.0.0.1:{port}".encode(), f"localhost:{port}".encode()}
        hosts = [value.lower() for name, value in scope["headers"] if name == b"host"]
        if len(hosts) != 1 or hosts[0] not in own:
            answer = Response("This page answers only to its own address.\n", 403)
        elif scope["method"] != "GET":
            answer = Response("This page can only be read.\n", 405, {"Allow": "GET"})
        else:
            answer = self._app
        try:
            await answer(scope, receive, send_with_headers)
        except Exception:
            # The error could hold text of a case, so it is not written anywhere.
            if not is_started:
                answer = Response("whodiffit could not make this page.\n", 500)
                await answer(scope, receive, send_with_headers)


def serve(say_address: Callable[[str], None]) -> None:
    """Until Ctrl-C. The port is a free one, chosen by the system."""
    settings = uvicorn.Config(
        LocalOnly(make_pages()),
        host="127.0.0.1",
        port=0,
        lifespan="off",
        ws="none",
        log_config=None,
        access_log=False,
        proxy_headers=False,
        server_header=False,
        timeout_graceful_shutdown=1,
    )
    with settings.bind_socket() as listener:
        listener.listen()  # before anybody gets the address
        say_address(f"http://127.0.0.1:{listener.getsockname()[1]}")
        with suppress(KeyboardInterrupt):  # Ctrl-C is how a person stops it
            uvicorn.Server(settings).run(sockets=[listener])
