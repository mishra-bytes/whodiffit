"""The local web page (docs/SECURITY.md section 8, docs/DESIGN.md), as the real command runs it."""

import http.client
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import time
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace

import pytest
from scripted_model import COMPARE, ScriptedModel, asks, says, suggest
from scripted_model import test_of as prove
from started_case import StartedCase
from table_api import TableApi, with_headers

from whodiffit.db import LocalFiles, open_database, open_to_read
from whodiffit.investigation import investigate
from whodiffit.redact import Hidden

NOWHERE = "http://127.0.0.1:9"
P, T = "pass", "target failure"
COMMAND = Path(sys.executable).with_name("whodiffit")
IMAGE = "<img src=//evil.test/i.png onerror=alert(1)><script src=//evil.test></script>"
EVIL = f"\n`````\n{IMAGE}\n\"'></td></pre><a href=javascript:alert(1)>x</a>\n```\n"
API = ("/api/cases", "/api/cases/1", "/api/cases/1/steps", "/api/cases/1/report")
TOKEN = "eyJhbGciOiJub25l.eyJtYWRlIjoidXAifQ.bWFkZS11cA"
# Prints every address that the program listens on, then runs the command.
WATCHED = """
import sys
sys.addaudithook(lambda name, given: name == "socket.bind" and print("bind", given[1], flush=True))
from whodiffit.cli import main
sys.argv = ["whodiffit", "web"]
main()
"""


@pytest.fixture
def database():
    with open_database() as opened:
        yield opened


class Seen(HTMLParser):
    """What a browser makes of a page: its elements and its text."""

    def __init__(self, page: str):
        super().__init__()
        self.elements: list[tuple[str, dict]] = []
        self.words: list[str] = []
        self.blocks: list[str] = []
        self.feed(page)
        self.text = " ".join(" ".join(self.words).split())

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))
        if tag == "pre":
            self.blocks.append("")

    def handle_data(self, data):
        self.words.append(data)
        if self.elements and self.elements[-1][0] == "pre" and self.blocks:
            self.blocks[-1] += data

    def handle_endtag(self, tag):
        self.elements.append((f"/{tag}", {}))


def rows_of(page: str, table: str) -> list[list[str]]:
    """The text of each cell of one table, without its heading."""
    body = re.search(rf'id="{table}".*?<tbody>(.*?)</tbody>', page, re.DOTALL)[1]
    return [
        [Seen(cell).text for cell in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.DOTALL)]
        for row in re.findall(r"<tr>(.*?)</tr>", body, re.DOTALL)
    ]


@contextmanager
def web_page(command=(COMMAND, "web"), browser="true"):
    """Runs the command. It is stopped with Ctrl-C, also if the test fails.

    `browser` is a program that does nothing, so no window opens.
    """
    settings = os.environ | {"BROWSER": str(browser), "PYTHONUNBUFFERED": "1"}
    process = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=settings
    )
    page = SimpleNamespace(process=process, said="")
    try:
        while "Press Ctrl-C" not in page.said:
            line = process.stdout.readline()
            assert line, process.stderr.read()
            page.said += line
        page.port = int(re.search(r"http://localhost:(\d+)", page.said)[1])
        page.get = lambda path, **options: ask(page.port, path, **options)
        page.json = lambda path: json.loads(page.get(path).text)
        yield page
    finally:
        process.send_signal(signal.SIGINT)
        try:
            _, page.errors = process.communicate(timeout=10)
        finally:
            process.kill()


def ask(port, path, method="GET", hosts=None) -> SimpleNamespace:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.putrequest(method, path, skip_host=True)
        for host in [f"127.0.0.1:{port}"] if hosts is None else hosts:
            connection.putheader("Host", host.replace("PORT", str(port)))
        connection.endheaders()
        reply = connection.getresponse()
        text = reply.read().decode()
        return SimpleNamespace(status=reply.status, headers=reply.headers, text=text)
    finally:
        connection.close()


def dump(file: Path) -> list[str]:
    connection = sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True)
    try:
        return list(connection.iterdump())
    finally:
        connection.close()


def table_case(folder, database, *causes: str, **options) -> TableApi:
    """A case in which only request headers differ. It fails if all of one cause is bad."""
    options = with_headers("a", "b") | options
    started = StartedCase(folder, database, NOWHERE, sleep=lambda _: None, **options)
    return TableApi(started, lambda bad: T if any(set(names) <= bad for names in causes) else P)


def solve(api: TableApi, tell=lambda _: None) -> None:
    investigate(api.started.started, api.started.database, tell)


# --- Who can reach it


@pytest.mark.covers("SE-55")
def test_only_its_own_address_is_answered(tmp_path, database):
    solve(table_case(tmp_path / "case", database, "a"))
    with web_page() as page:
        for good in ("127.0.0.1:PORT", "localhost:PORT", "LOCALHOST:PORT"):
            assert page.get("/", hosts=[good]).status == 200
        for path in ("/", "/cases/1", *API, "/static/app.css", "/nothing"):
            for bad in (
                ["evil.test"],
                ["evil.test:PORT"],
                ["127.0.0.1"],
                ["127.0.0.1:1"],
                ["localhost"],
                ["127.0.0.1:PORT.evil.test"],
                ["127.0.0.1:PORT@evil.test"],
                ["[::1]:PORT"],
                ["0.0.0.0:PORT"],
                [""],
                [],
                ["127.0.0.1:PORT", "evil.test"],
            ):
                reply = page.get(path, hosts=bad)
                assert reply.status in (400, 403), (path, bad)
                assert "Orders are refused" not in reply.text and "<html" not in reply.text


def test_it_listens_only_on_this_computer():
    with web_page((sys.executable, "-c", WATCHED)) as page:
        assert re.findall(r"bind (.*)", page.said) == ["('127.0.0.1', 0)"]
        assert "Another person who is signed in to this computer" in page.said


@pytest.mark.covers("SE-56")
def test_it_only_reads(tmp_path, database):
    solve(table_case(tmp_path / "case", database, "a"))
    before = dump(LocalFiles().database)
    with web_page() as page:
        for path in ("/", "/cases/1", *API, "/static/app.css", "/nothing"):
            for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD", "TRACE", "ODD"):
                reply = page.get(path, method=method)
                assert (reply.status, reply.headers["Allow"]) == (405, "GET"), (path, method)
        assert page.get("/cases/1").status == 200
    assert dump(LocalFiles().database) == before
    with open_to_read() as opened, pytest.raises(sqlite3.OperationalError, match="readonly"):
        opened.update("cases", 1, state="stopped")


@pytest.mark.covers("SE-57")
def test_there_are_no_automatic_pages():
    with web_page() as page:
        for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect", "/static/"):
            assert page.get(path).status == 404
        for path in ("/static/..%2fapp.py", "/static/%2e%2e/app.py", "/static/../app.py"):
            assert page.get(path).status == 404


def test_every_reply_keeps_other_sites_out():
    with web_page() as page:
        replies = [page.get(path) for path in ("/", "/static/app.css", "/cases/7", "/nothing")]
        replies += [page.get("/api/cases"), page.get("/api/cases/7")]
        replies += [page.get("/", method="POST"), page.get("/", hosts=["evil.test"])]
    assert [reply.status for reply in replies] == [200, 200, 404, 404, 200, 404, 405, 403]
    for reply in replies:
        rules = dict(
            rule.split(" ", 1) for rule in reply.headers["Content-Security-Policy"].split("; ")
        )
        assert rules.pop("default-src") == "'none'" and rules.pop("frame-ancestors") == "'none'"
        assert rules.pop("require-trusted-types-for") == "'script'"
        assert rules["trusted-types"] == "'none'"
        assert set(rules.values()) <= {"'self'", "'none'"}
        assert reply.headers["Cache-Control"] == "no-store"
        assert reply.headers["X-Content-Type-Options"] == "nosniff"
        assert reply.headers["X-Frame-Options"] == "DENY"
        assert reply.headers["Cross-Origin-Resource-Policy"] == "same-origin"
        assert not [name for name in reply.headers if name.lower().startswith("access-control")]
        assert "server" not in reply.headers


def test_the_page_loads_only_its_own_files(tmp_path, database):
    solve(table_case(tmp_path / "case", database, "a"))
    with web_page() as page:
        for path in ("/", "/cases/1", "/nothing"):
            for tag, values in Seen(page.get(path).text).elements:
                assert tag not in ("iframe", "img", "form", "object", "base"), tag
                assert tag != "script" or values["src"] == "/static/app.js"
                assert not [name for name in values if name.startswith("on") or name == "style"]
                for name in ("href", "src"):
                    assert re.match(r"/(?!/)|#main$", values.get(name, "/")), values
        style = page.get("/static/app.css")
        assert style.headers["Content-Type"].startswith("text/css")
        assert "url(" not in style.text and "@import" not in style.text


# --- Text that is not trusted, and secrets


def hostile_case(folder, database) -> TableApi:
    options = with_headers("a", "b")
    options["failing"]["settings"] = {EVIL: EVIL}
    change = options["change"]
    options["change"] = lambda text: re.sub(
        r'(?m)^(name|api) = ".*"$', lambda m: f"{m[1]} = {json.dumps(EVIL)}", change(text), count=2
    )
    api = table_case(folder, database, "a", **options)
    api.replies[T] = (403, {"code": "permission_missing", EVIL: EVIL}, {})
    return api


def with_ai(api: TableApi, *replies) -> None:
    """The agent is reminded once when it stops, so there are two more replies."""
    started, yes = api.started.started, lambda question: True
    started.approvals._ask = started.changes._ask = yes
    investigate(
        started,
        api.started.database,
        lambda _: None,
        yes,
        ScriptedModel(*replies, *map(says, ("Stop", "Done"))),
    )


@pytest.mark.covers("SE-51")
def test_text_from_outside_is_shown_as_text(tmp_path, database):
    """In a name, a path, a value, a reply, and in everything that the AI wrote."""
    api = hostile_case(tmp_path / "case", database)
    odd = (EVIL, {"why": EVIL})
    with_ai(
        api,
        asks(COMPARE),
        asks(odd, text=EVIL),
        asks(suggest("D1", why=EVIL)),
        says(EVIL),
        says(EVIL),
    )
    assert database.select("steps")
    with web_page() as page:
        for path, least in (("/", 2), ("/cases/1", 8)):
            reply = page.get(path)
            seen = Seen(reply.text)
            assert reply.status == 200 and seen.text.count("evil.test") >= least
            for tag, values in seen.elements:
                assert tag != "img" and (tag != "script" or values["src"].startswith("/static/"))
                assert "evil" not in str(values) and "javascript" not in str(values)
                assert "onerror" not in values


def test_control_characters_are_shown_as_text(tmp_path, database):
    api = table_case(tmp_path / "case", database, "a")
    solve(api)
    odd = "a\x1b[2Jb\u202ec\x00d\x9be"
    database.update("cases", 1, name=Hidden(odd))
    with web_page() as page:
        for path in ("/", "/cases/1"):
            text = page.get(path).text
            assert not re.search("[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e]", text)
            assert "[2Jb" in text
        for case in (page.json("/api/cases")[0], page.json("/api/cases/1")):
            assert case["name"].isprintable() and "[2Jb" in case["name"]


@pytest.mark.covers("SE-38")
@pytest.mark.parametrize("is_built", [True, False], ids=["report saved", "report not built yet"])
def test_a_token_that_was_put_into_the_database_is_left_out(tmp_path, database, is_built):
    api = table_case(tmp_path / "case", database, "a")
    if is_built:
        with_ai(api, asks(COMPARE), asks(suggest("D1")), says("Nothing found."))
        (saved,) = database.select("reports")
        assert database.select("causes")
        text = f'{saved["markdown"].text}\n{TOKEN}\n"api_key": "made-up-word"\n'
        write = database._connection.execute
        write("UPDATE reports SET markdown = ?", [text])
        write("UPDATE steps SET content_json = ? WHERE kind = 'start'", [json.dumps({"x": TOKEN})])
    else:
        api.started.runner.check_start()
        for request in database.select("requests"):
            reply = json.loads(request["response_json"].text)
            reply["body"] = {"token": "made-up-word", "text": f"see {TOKEN}"}
            database.update("requests", request["id"], response_json=Hidden(json.dumps(reply)))
    database.update("cases", 1, name=Hidden(f"see {TOKEN}"), api=Hidden(TOKEN))
    for table, column in (("cases", "stop_reason"), ("causes", "label_reason"),
                          ("tests", "invalid_reason")):  # fmt: skip
        database._connection.execute(f"UPDATE {table} SET {column} = ?", [f"see {TOKEN}"])
    with web_page() as page:
        pages = [page.get(path) for path in ("/", "/cases/1", *API)]
    assert pages[0].status == 200 and "looks like a secret" in pages[0].text
    for reply in pages:
        assert "eyJ" not in reply.text and "made-up-word" not in reply.text
    assert "eyJ" not in page.said + page.errors


def test_an_error_shows_nothing_of_the_case(tmp_path, database):
    solve(table_case(tmp_path / "case", database, "a"))
    database.update("cases", 1, rules_json=Hidden('{"private words": 1}'))
    with web_page() as page:
        reply = page.get("/cases/1")
        assert reply.status == 500 and "private words" not in reply.text
        assert reply.headers["Content-Security-Policy"]
        assert page.get("/").status == 200  # the rest still works
    assert page.errors == ""


# --- The same results as on the command line


def test_the_page_shows_the_report_word_for_word(tmp_path):
    with open_database() as database:
        with_ai(
            table_case(tmp_path / "case", database, "ab"),
            asks(COMPARE),
            asks(suggest("D1", why="Look at *a* | `b`")),
            says("I am done."),
        )
    with web_page() as page:
        seen = Seen(page.get("/cases/1").text)
        # Reading takes no lock, so both work at the same time.
        done = subprocess.run([COMMAND, "report", "1"], capture_output=True, text=True)
    assert done.returncode == 0 and "## The failure" in done.stdout
    blocks, words, fence = [], [], None
    for line in done.stdout.rstrip("\n").split("\n"):
        if fence is None and re.fullmatch("`{3,}text", line):
            fence = line.removesuffix("text")
            blocks.append([])
        elif line == fence:
            fence = None
        elif fence is not None:
            blocks[-1].append(line)
        elif not re.fullmatch(r"[| -]*", line):
            words += re.sub(r"[|*`]|^#+ |^- ", " ", line).split()
    *shown, _ = seen.blocks  # the last one is the short report that can be copied
    assert shown == ["\n".join(block) for block in blocks]
    outside = " ".join(words[words.index("case") + 2 :])
    assert outside in " ".join(words_outside_blocks(seen))


def words_outside_blocks(seen: Seen) -> list[str]:
    inside = set(seen.blocks)
    return " ".join(word for word in seen.words if word not in inside).split()


def test_a_running_case_can_be_read_and_is_not_disturbed(tmp_path, database):
    """The page shows exactly what is saved so far. The case holds the lock and goes on writing."""
    api = table_case(tmp_path / "case", database, "ab")
    seen = []

    with web_page() as page:

        def look(_) -> None:
            labels = [cause["label"] for cause in database.select("causes")]
            tested = {test["cause_id"] for test in database.select("tests", state="running")}
            now = [
                cause["label"] or ("Testing" if cause["id"] in tested else "Not labelled yet")
                for cause in database.select("causes")
            ]
            with database.transaction():  # also in the middle of saving something
                reply = page.get("/cases/1")
            shown = Seen(reply.text)
            assert reply.status == 200 and "To stop, press Ctrl-C in the terminal." in shown.text
            assert "Full report" not in shown.text
            assert sorted(row[1] for row in rows_of(reply.text, "t-causes")) == sorted(now)
            seen.append((len(database.select("tests")), tuple(labels)))

        solve(api, look)
        after = page.get("/cases/1").text
        assert "Proven" in Seen(page.get("/").text).text
    assert len(set(seen)) > 1
    assert "Result: a cause is Verified." in Seen(after).text
    assert [row[1:] for row in rows_of(after, "proof")] == [
        ["Fails 403 permission_missing", "Works 200 OK", "Fails 403 permission_missing"],
        ["Works 200 OK", "Fails 403 permission_missing", "Works 200 OK"],
    ]
    assert database.select("cases")[0]["state"] == "finished"


@pytest.mark.parametrize(
    ("changed", "words"),
    [
        ({"state": "running", "result": None}, "Testing"),
        ({"state": "unfinished", "result": None, "valid": 0}, "Did not finish"),
        ({"valid": 0}, "Now works, but not valid"),
        ({"result": "unclear"}, "Unclear"),
    ],
)
def test_the_tests_only_repeat_what_is_saved(tmp_path, database, changed, words):
    solve(table_case(tmp_path / "case", database, "a"))
    (cause,) = [each for each in database.select("causes") if each["label"] == "Verified"]
    tests = database.select("tests", cause_id=cause["id"])
    (repair,) = [each for each in tests if (each["kind"], each["round"]) == ("repair", 1)]
    database.update("tests", repair["id"], **changed)
    with web_page() as page:
        rows = rows_of(page.get("/cases/1").text, "t-tests")
    found = {row[0]: row[3] for row in rows if "round" in row[0]}
    assert found == {
        "Repair, round 1": words,
        "Break, round 1": "Now fails",
        "Repair, round 2": "Now works",
        "Break, round 2": "Now fails",
    }


# --- The addresses that the page's own script reads


def test_the_saved_results_as_json(tmp_path):
    with open_database() as database:
        with_ai(table_case(tmp_path / "case", database, "ab"), asks(COMPARE), asks(suggest("D1")))
        labels = [cause["label"] for cause in database.select("causes")]
        tests = [(test["id"], test["result"]) for test in database.select("tests")]
        numbers = [step["number"] for step in database.select("steps")]
    with web_page() as page:
        (listed,), case = page.json("/api/cases"), page.json("/api/cases/1")
        report = page.json("/api/cases/1/report")["markdown"]
        steps = {after: page.json(f"/api/cases/1/steps?after={after}") for after in (0, 3, 999)}
        assert page.get("/api/cases").headers["Content-Type"] == "application/json"
        done = subprocess.run([COMMAND, "report", "1"], capture_output=True, text=True)
    assert listed == {name: case[name] for name in listed} and listed["state"] == "finished"
    assert [cause["label"] for cause in case["causes"]] == labels
    assert [(test["id"], test["result"]) for test in case["tests"]] == tests
    assert [each["path"] for each in case["differences"]] == [
        "/request/headers/x-a",
        "/request/headers/x-b",
    ]
    assert case["has_report"] and report.strip() == done.stdout.strip()
    assert [step["number"] for step in steps[0]] == numbers == list(range(1, len(numbers) + 1))
    assert steps[3] == steps[0][3:] and steps[999] == []


@pytest.mark.parametrize(
    "path",
    ["cases/2", "cases/0", "cases/2/steps", "cases/2/report", "cases/1/steps?after=-1",
     "cases/1/steps?after=x", f"cases/1/steps?after={2**70}", "x"],
)  # fmt: skip
def test_an_unknown_address_is_404_as_json(tmp_path, database, path):
    solve(table_case(tmp_path / "case", database, "a"))
    with web_page() as page:
        assert page.get(f"/api/{path}").status == 404
        assert page.json(f"/api/{path}") == {"error": "There is no such page or case."}


def test_only_a_case_without_a_report_updates_itself(tmp_path, database):
    solve(table_case(tmp_path / "case", database, "a"))
    api = table_case(tmp_path / "second", database, "a")
    api.started.runner.check_start()
    with web_page() as page:
        assert "live.js" not in page.get("/").text + page.get("/cases/1").text
        seen = Seen(page.get("/cases/2").text)
        scripts = [values for tag, values in seen.elements if tag == "script"]
        assert [each["src"] for each in scripts] == ["/static/app.js", "/static/live.js"]


@pytest.mark.parametrize("name", ["app.js", "live.js"])
def test_the_scripts_only_add_text(name):
    with web_page() as page:
        script = page.get(f"/static/{name}")
    assert script.headers["Content-Type"].startswith("text/javascript")
    # None of these is there, because they would make elements out of a text.
    for word in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "DOMParser",
                 "eval", "Function(", "setAttribute", "ContextualFragment", "http"):  # fmt: skip
        assert word not in script.text, word


def test_only_the_sign_of_a_running_case_moves():
    """The list and the board change at once, and a click is never lost in an animation."""
    with web_page() as page:
        style = page.get("/static/app.css").text
        scripts = page.get("/static/app.js").text + page.get("/static/live.js").text
    assert re.findall(r"@keyframes (\w+)", style) == ["spin", "beat"]
    assert "transition" not in style and "ransition" not in scripts
    assert "animate(" not in scripts
    # If only a part of the icon turned, the browser would lay out the page in each frame.
    assert "svg:has(>.spin){animation:spin" in style and "\n.spin{" not in style


def test_rows_are_not_marked_while_the_page_scrolls():
    with web_page() as page:
        style, script = (page.get(f"/static/{name}").text for name in ("app.css", "app.js"))
    assert "document.body.dataset.scrolls = ''" in script
    for marked in (".reports tr:hover", ".reports .name:hover", ".ticket:hover"):
        assert f"[data-scrolls] {marked}" in style


def test_new_steps_can_be_read_while_the_agent_works(tmp_path, database):
    """A call that still waits for its answer is not a step yet."""
    api = table_case(tmp_path / "case", database, "ab")
    seen = []

    with web_page() as page:

        def look() -> None:
            found = page.json("/api/cases/1")
            assert (found["state"], found["has_report"]) == ("running", False)
            seen.append([step["number"] for step in page.json("/api/cases/1/steps")])

        def replies(*calls):
            def reply():
                look()
                return asks(*calls)

            return reply

        with_ai(api, replies(COMPARE), replies(suggest("D1")), replies(suggest("D2")))
        assert page.json("/api/cases/1")["has_report"]
    assert seen == [[1], [1, 2, 3], [1, 2, 3, 4, 5]]


def test_the_closing_note_is_no_step_before_it_is_there(tmp_path, database):
    """The case has ended then, but the AI still writes and there is no report yet."""
    api = table_case(tmp_path / "case", database, "a")
    seen = []

    with web_page() as page:

        def note():
            seen.append((page.json("/api/cases/1"), page.json("/api/cases/1/steps")))
            assert "If whodiffit is still running" in Seen(page.get("/cases/1").text).text
            return says("The setting a is the cause.")

        with_ai(api, asks(COMPARE), asks(suggest("D1")), asks(prove("C1")), note)
        after = page.json("/api/cases/1/steps")
    ((case, steps),) = seen
    assert (case["state"], case["has_report"]) == ("finished", False)
    assert [step["number"] for step in steps] == list(range(1, 8))
    assert after[:7] == steps and after[7]["title"] == "The AI agent wrote its closing note"


def test_a_step_that_was_cut_off_is_named_once_there_is_a_report(tmp_path, database):
    api = table_case(tmp_path / "case", database, "a")
    with_ai(api, asks(COMPARE), says("Stop"))
    (last,) = database.select("steps")[-1:]
    database.update("steps", last["id"], content_json=None)
    with web_page() as page:
        assert page.json("/api/cases/1/steps")[-1]["title"].startswith("The program ended before")


# --- When there is nothing to show


def test_without_any_case_the_page_says_how_to_start(empty_home_folder):
    with web_page() as page:
        text = page.get("/").text
        assert "No cases yet" in text and "--no-ai" in text  # the AI costs money
        assert page.get("/cases/1").status == 404
    assert not (empty_home_folder / ".whodiffit").exists()  # nothing was made


@pytest.mark.parametrize("path", ["/cases/2", "/cases/0", "/cases/x", f"/cases/{2**70}", "/x"])
def test_an_unknown_case_or_page_is_404(tmp_path, database, path):
    solve(table_case(tmp_path / "case", database, "a"))
    with web_page() as page:
        reply = page.get(path)
        assert reply.status == 404 and "There is no such page or case." in reply.text


def test_a_case_that_waits_for_the_user_is_not_called_refused(tmp_path, database, monkeypatch):
    """It is saved as `refused` until every question is answered with yes."""
    seen = []

    with web_page() as page:

        def answer(_, question) -> bool:
            seen.append((page.get("/").text, page.get("/cases/1").text))
            return True

        monkeypatch.setattr(StartedCase, "answer", answer)
        table_case(tmp_path / "case", database, "a")
        running = Seen(page.get("/cases/1").text)
    assert seen
    for listed, shown in seen:
        assert "Not started" in listed and "refused" not in Seen(listed).text
        case = Seen(shown)
        assert "whodiffit is waiting for your answer in the terminal" in case.text
        # So the page can notice when it starts.
        assert "/static/live.js" in shown and "data-not-started" in dict(case.elements)["body"]
    assert "data-not-started" not in dict(running.elements)["body"]


def test_a_browser_in_the_terminal_gets_the_page(tmp_path):
    """Such a browser keeps the command that opened it waiting until it is closed."""
    browser, found = tmp_path / "browser", tmp_path / "found"
    browser.write_text(
        f"#!{sys.executable}\nimport pathlib, sys, urllib.request\n"
        f"text = urllib.request.urlopen(sys.argv[1], timeout=5).read()\n"
        f"pathlib.Path({str(found)!r}).write_bytes(text)\n"
    )
    browser.chmod(0o700)
    with web_page(browser=browser):
        for _ in range(100):
            if found.exists() and "</html>" in found.read_text():
                break
            time.sleep(0.1)
    assert "No cases yet" in found.read_text()


@pytest.mark.parametrize("damage", ["newer", "damaged", "empty"])
def test_a_database_that_cannot_be_used_is_not_changed(damage):
    with open_database():
        pass
    file = LocalFiles().database
    if damage == "newer":
        connection = sqlite3.connect(file, autocommit=True)
        connection.execute("PRAGMA user_version = 99")
        connection.close()
    else:
        file.write_bytes(b"not a database" * 100 if damage == "damaged" else b"")
    before = file.read_bytes()
    with web_page() as page:
        reply = page.get("/")
    words = "version 99" if damage == "newer" else "The database cannot be read."
    assert reply.status == 500 and words in reply.text
    assert file.read_bytes() == before and page.errors == ""


def test_ctrl_c_stops_it():
    with web_page() as page:
        assert page.get("/").status == 200
    assert page.process.returncode == 0 and page.errors == ""
    with pytest.raises(ConnectionRefusedError):
        page.get("/")
