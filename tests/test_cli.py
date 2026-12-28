"""The terminal: questions, control characters and crashes."""

import json
import os
import pty
import select
import subprocess
import sys
from pathlib import Path

import pytest
from practice_shop import change_region, practice_shop
from started_case import TOKENS, StartedCase

from whodiffit.cli import Screen, printable
from whodiffit.db import open_database
from whodiffit.redact import Hidden, Hider, Known, SecretFound

ROOT = Path(__file__).parents[1]
ASK = "from whodiffit.cli import Screen\nprint('answer:', Screen().ask('May I?'))"


def at_a_terminal(command: list, typed: list[tuple[str, str]], **environment: str) -> str:
    """A real terminal, with a person who types each text once they see the words before it."""
    person, terminal = pty.openpty()
    process = subprocess.Popen(
        command,
        cwd=ROOT,
        env=os.environ | environment,
        stdin=terminal,
        stdout=terminal,
        stderr=terminal,
    )
    os.close(terminal)
    seen, answered = "", 0
    waiting = list(typed)
    while select.select([person], [], [], 20)[0]:
        try:
            part = os.read(person, 65536)
        except OSError:  # Linux says so when the program has ended
            break
        if not part:
            break
        seen += part.decode("utf-8", "replace")
        while waiting and waiting[0][0] in seen[answered:]:
            words, text = waiting.pop(0)
            answered = seen.index(words, answered) + len(words)
            os.write(person, text.encode())
    os.close(person)
    process.wait(20)
    return seen.replace("\r\n", "\n")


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
def test_without_a_terminal_the_answer_is_no():
    done = subprocess.run(
        [sys.executable, "-c", ASK], cwd=ROOT, input="yes\n", capture_output=True, text=True
    )
    assert "answer: False" in done.stdout
    assert "no person at the terminal" in done.stdout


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
