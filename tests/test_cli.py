"""The terminal: questions, control characters and crashes."""

import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from made_up_case import CASE, write_case
from practice_shop import DEVELOPMENT, case_of, change_region, practice_shop
from settings_api import SettingsApi, settings_case
from started_case import TOKENS, StartedCase
from terminal import at_a_terminal

from practice_api.launcher import PracticeApi
from whodiffit import cli
from whodiffit.cli import Screen, printable
from whodiffit.db import open_database
from whodiffit.redact import Hidden, Hider, Known, SecretFound

ROOT = Path(__file__).parents[1]
ASK = "from whodiffit.cli import Screen\nprint('answer:', Screen().ask('May I?'))"


@pytest.mark.covers("SE-24")
@pytest.mark.parametrize(
    ("typed", "answer"),
    [("yes\n", True), ("\n", False), ("\x04", False), ("y\n", False), ("YES\n", False)],
)
def test_only_yes_counts_as_yes(typed, answer):
    seen = at_a_terminal([sys.executable, "-c", ASK], [("means no.", typed)])
    assert "May I?" in seen
    assert f"answer: {answer}" in seen


@pytest.mark.covers("SE-24")
@pytest.mark.parametrize("second", ["ask", "ask_text"])
def test_what_was_typed_before_a_question_is_no_answer_to_it(second):
    """Such as a second `yes` by accident."""
    code = f"""
import time
from whodiffit.cli import Screen
print("first:", Screen().ask("One?"))
time.sleep(0.3)
print("second:", Screen().{second}("Two?"))
"""
    seen = at_a_terminal(
        [sys.executable, "-c", code],
        [("means no.", "yes\nyes\nyes\n")] + [("means no." if second == "ask" else "Two?", "no\n")],
    )
    assert "first: True" in seen
    assert f"second: {'False' if second == 'ask' else 'no'}" in seen


@pytest.mark.covers("SE-24")
def test_without_a_terminal_the_answer_is_no():
    done = subprocess.run(
        [sys.executable, "-c", ASK], cwd=ROOT, input="yes\n", capture_output=True, text=True
    )
    assert "answer: False" in done.stdout
    assert "no person at the terminal" in done.stdout


ASK_SECRET = """
import sys, termios
from whodiffit.cli import Screen
answer = Screen().ask_secret("Type it.", {seconds})
echo = sys.stdin.isatty() and bool(termios.tcgetattr(0)[3] & termios.ECHO)
print("letters:", len(answer), "echo:", echo)
"""


@pytest.mark.parametrize(
    ("typed", "seconds", "letters"),
    [("made-up-token\n", None, 13), ("made-up-token\n", 20, 13), ("\n", None, 0)]
    + [("\x04", None, 0), ("made-up", 0.5, 0), ("", 0, 0), ("", -1, 0)],
)
def test_a_secret_is_typed_without_being_shown(typed, seconds, letters):
    command = [sys.executable, "-c", ASK_SECRET.format(seconds=seconds)]
    seen = at_a_terminal(command, [("It is not shown.", typed)])
    assert f"letters: {letters} echo: True" in seen
    assert "made-up" not in seen


def test_no_secret_is_read_without_a_terminal():
    done = subprocess.run(
        [sys.executable, "-c", ASK_SECRET.format(seconds=None)],
        cwd=ROOT,
        input="made-up-token\n",
        capture_output=True,
        text=True,
    )
    assert "letters: 0" in done.stdout


@pytest.mark.covers("SE-50")
@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("\x1b[2J\x1b[1;1Hyes", "\\u{1b}[2J\\u{1b}[1;1Hyes"),
        ("\x1b]0;title\x07", "\\u{1b}]0;title\\u{7}"),
        ("a\rb\bc\x7f\x9b", "a\\u{d}b\\u{8}c\\u{7f}\\u{9b}"),
        ("left\u202eright", "left\\u{202e}right"),
        (
            "no\u200bwidth\u2028\u00a0\u3164\ufe0f",
            "no\\u{200b}width\\u{2028}\\u{a0}\\u{3164}\\u{fe0f}",
        ),
        ("\U000e0041", "\\u{e0041}"),
        ("two\nlines, \u00f6 \u65e5\u672c", "two\nlines, \u00f6 \u65e5\u672c"),
    ],
)
def test_control_characters_are_shown_as_codes(capsys, text, shown):
    assert printable(text) == shown
    Screen().show(text)
    assert capsys.readouterr().out == shown + "\n"


def test_the_screen_checks_for_secrets_once_more(capsys):
    screen = Screen()
    screen.hider = Hider([Known("made-up-token")])
    with pytest.raises(SecretFound):
        screen.show("the token is made-up-token")
    assert capsys.readouterr().out == ""


def test_an_error_message_with_a_secret_is_replaced(capsys):
    screen = Screen()
    screen.hider = Hider([Known("made-up-token")])
    screen.show_error("no file named made-up-token\x1b")
    screen.show_error("no file\x1b")
    shown = capsys.readouterr().err
    assert "made-up-token" not in shown and "no file\\u{1b}\n" in shown


CRASH = """
import sys
from whodiffit import cli
{patch}
@cli.app.command()
def crash():
    token = "made-up-token-for-1001"
    raise {error}(f"the token is {{token}}")
sys.argv = ["whodiffit", "crash"]
cli.main()
"""


@pytest.mark.covers("SE-39")
@pytest.mark.parametrize("error", ["ValueError", "KeyError", "RecursionError", "UnicodeError"])
def test_a_crash_shows_only_where_it_happened(error):
    done = subprocess.run(
        [sys.executable, "-c", CRASH.format(patch="", error=error)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env=os.environ | {"TYPER_STANDARD_TRACEBACK": "1"},
    )
    assert done.returncode == 1
    assert error in done.stderr and "<string>, line" in done.stderr
    assert "made-up-token" not in done.stdout + done.stderr


def test_the_program_starts():
    command = Path(sys.executable).with_name("whodiffit")
    done = subprocess.run([command, "--help"], capture_output=True, text=True)
    assert done.returncode == 0 and "Usage" in done.stdout


def test_f8_one_command_runs_a_whole_case(tmp_path, empty_home_folder):
    """One credential is typed, and the record of an earlier case is lost."""
    program = Path(sys.executable).with_name("whodiffit")
    fault = DEVELOPMENT / "case-001/fault.toml"
    options, folder = case_of(fault), tmp_path / "case"
    tokens = options["environment"]
    with open_database():
        pass
    (empty_home_folder / ".whodiffit/whodiffit.db").unlink()
    with PracticeApi(fault, tmp_path / "requests.jsonl") as api:
        text = options["change"](CASE.replace("http://127.0.0.1:8000", api.address))
        write_case(folder, text, options["working"], options["failing"])
        typed = [("Have you checked every test setup", "")] + [("means no.", "yes\n")] * 2
        typed += [("It is not shown.", f"{tokens['CUSTOMER_B_TOKEN']}\n")]
        typed += [("means no.", "yes\n")] * 200
        given = {"CUSTOMER_A_TOKEN": tokens["CUSTOMER_A_TOKEN"]}
        seen = at_a_terminal([program, "run", folder, "--no-ai"], typed, **given)
    assert "**Verified**" in seen and "`whodiffit report 1`" in seen
    assert not any(token in seen for token in tokens.values())
    again = subprocess.run([program, "report", "1"], capture_output=True, text=True)
    assert again.returncode == 0 and "**Verified**" in again.stdout
    assert again.stdout.strip() in seen


@pytest.mark.parametrize("problem", [KeyboardInterrupt, ValueError])
@pytest.mark.parametrize("is_changed", [True, False])
def test_the_user_is_told_how_to_restore_if_a_run_is_interrupted(
    tmp_path, monkeypatch, capsys, problem, is_changed
):
    def interrupted(started, *_):
        if is_changed:
            change_region(StartedCase.__new__(StartedCase).around(started))
        raise problem

    screen = Screen()
    monkeypatch.setattr(cli, "screen", screen)
    monkeypatch.setattr(screen, "ask", lambda question: True)
    monkeypatch.setattr(cli, "investigate", interrupted)
    for name, value in TOKENS.items():
        monkeypatch.setenv(name, value)
    with practice_shop(tmp_path) as api:
        text = CASE.replace("http://127.0.0.1:8000", api.address)
        with pytest.raises(problem):
            cli.run(write_case(tmp_path / "case", text), no_ai=True)
    warning = capsys.readouterr().err
    assert ("`whodiffit restore 1`" in warning) == is_changed
    assert ("  /settings/region in the failing setup\n" in warning) == is_changed


@pytest.mark.parametrize("presses", [1, 2])
def test_ctrl_c_while_a_setting_is_put_back_names_the_setting(
    tmp_path, monkeypatch, capsys, presses
):
    """The undo is on its way and is never sent twice. A second Ctrl-C comes during the message."""
    made = settings_case("a", times={"a": (0, 1, 'longest_effect_seconds = 0\naudit_log = "x"\n')})
    screen, left = Screen(), cli.leftovers
    monkeypatch.setattr(cli, "screen", screen)
    monkeypatch.setattr(screen, "ask", lambda question: True)
    for name, value in TOKENS.items():
        monkeypatch.setenv(name, value)

    def pressed(*given):
        if presses == 2:
            signal.raise_signal(signal.SIGINT)
        return left(*given)

    def write(values, name, value):
        if values[name] == value:
            return
        if any(sent == "write a" for sent in api.sent[:-1]):  # the second one puts it back
            os.kill(os.getpid(), signal.SIGINT)
        else:
            values[name] = value

    monkeypatch.setattr(cli, "leftovers", pressed)
    with SettingsApi("a") as api:
        api.write = write
        text = made["change"](CASE.replace("http://127.0.0.1:8000", api.address))
        folder = write_case(tmp_path / "case", text, made["working"], made["failing"])
        with pytest.raises(KeyboardInterrupt):
            cli.run(folder, no_ai=True)
        assert api.values["cust-1001"] == {"a": 0}  # it is really still changed
    warning = capsys.readouterr().err
    assert "WARNING" in warning and "  /settings/a in the working setup\n" in warning
    assert warning.endswith("run `whodiffit restore 1`.\n")


def test_run_stops_if_the_lost_record_is_not_confirmed(tmp_path, empty_home_folder):
    with open_database():
        pass
    (empty_home_folder / ".whodiffit/whodiffit.db").unlink()
    program = Path(sys.executable).with_name("whodiffit")
    command = [program, "run", write_case(tmp_path / "case"), "--no-ai"]
    seen = at_a_terminal(command, [("means no.", "no\n")], **TOKENS)
    assert "nothing was sent" in seen and "CUSTOMER_A_TOKEN" not in seen


@pytest.mark.parametrize("command", [["check"], ["run", "--no-ai"]])
def test_the_key_of_the_ai_provider_is_no_credential_of_a_case(tmp_path, command):
    program = Path(sys.executable).with_name("whodiffit")
    key = {"ANTHROPIC_API_KEY": TOKENS["CUSTOMER_B_TOKEN"]}
    folder = write_case(tmp_path / "case")
    seen = at_a_terminal([program, *command, folder], [("means no.", "yes\n")], **TOKENS, **key)
    assert "the same as ANTHROPIC_API_KEY" in seen and TOKENS["CUSTOMER_B_TOKEN"] not in seen


def test_restore_shows_what_to_put_back_and_then_checks_it(tmp_path):
    command = [Path(sys.executable).with_name("whodiffit"), "restore", "1"]
    folder = tmp_path / "case"
    with practice_shop(tmp_path) as api:
        with open_database() as database:
            change_region(StartedCase(folder, database, api.address))

        nobody = subprocess.run(command, capture_output=True, text=True)
        assert 'original: "us"' in nobody.stdout and "[CUSTOMER_B_ID]" in nobody.stdout
        sent = len(api.requests())
        typed = [("path of the case folder", f"{folder}\n")] + [("means no.", "yes\n")] * 2
        key = {"ANTHROPIC_API_KEY": TOKENS["CUSTOMER_B_TOKEN"]}  # it must not go to this API
        refused = at_a_terminal(command, typed[:2], **TOKENS, **key)
        assert "the same as ANTHROPIC_API_KEY" in refused and len(api.requests()) == sent
        assert "NOT confirmed as undone" in at_a_terminal(command, typed, **TOKENS)
        api.change_setting("cust-1002", "region", "us")
        seen = at_a_terminal(command, typed, **TOKENS)
        assert "Change 1 is undone." in seen
        assert not any(token in seen for token in TOKENS.values())
        assert len(api.requests()) == sent + 2
    done = subprocess.run(command, capture_output=True, text=True)
    assert done.returncode == 0 and "no change that is still to be undone" in done.stdout


def test_restore_leaves_out_saved_text_that_looks_like_a_secret(tmp_path):
    """Such as in a database that somebody edited. No credential is known at this moment."""
    command = [Path(sys.executable).with_name("whodiffit"), "restore", "1"]
    with practice_shop(tmp_path) as api, open_database() as database:
        change_region(StartedCase(tmp_path / "case", database, api.address))
        (change,) = database.select("changes")
        steps = json.loads(change["undo_steps"].text)
        steps["undo"]["headers"]["authorization"] = "Bearer made-up-word-1"
        steps["undo"]["body"] = {"value": "us", "api_key": "made-up-word-2"}
        steps["change"] = "/settings/api_key"
        database.update(
            "changes",
            change["id"],
            undo_steps=Hidden(json.dumps(steps)),
            original_value=Hidden('"made-up-word-3"'),
        )
    seen = subprocess.run(command, capture_output=True, text=True)
    assert "made-up-word" not in seen.stdout + seen.stderr
    assert seen.stdout.count("looks like a secret") == 3
    assert "Bearer [CUSTOMER_B_TOKEN]" in seen.stdout  # the check, which was not touched
