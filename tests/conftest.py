"""Rules for every free test: no connection leaves this computer, and no real home folder."""

import ipaddress
import os
import signal
import sys
import time

import own_home
import pytest

LOOKUPS = {
    "socket.getaddrinfo",
    "socket.gethostbyname",
    "socket.gethostbyaddr",
    "socket.getnameinfo",
}
CONNECTIONS = {"socket.connect", "socket.sendto", "socket.sendmsg"}

outside_attempts: list[str] = []

# A shell starts a program in the background with Ctrl-C ignored. Some tests press it.
signal.signal(signal.SIGINT, signal.default_int_handler)


class OutsideConnection(Exception):
    """A test tried to reach something outside this computer."""


def is_this_computer(host: object) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if host in (None, "", "localhost"):
        return True
    try:
        return ipaddress.ip_address(str(host).split("%")[0]).is_loopback
    except ValueError:
        return False


def block_outside_connections(event: str, args: tuple) -> None:
    if event in LOOKUPS:
        host = args[0][0] if event == "socket.getnameinfo" else args[0]
    elif event in CONNECTIONS:
        address = args[1]
        if not isinstance(address, tuple):
            return  # a local socket file, or a message on an open connection
        host = address[0]
        if host == "":
            host = "0.0.0.0"
    else:
        return
    if not is_this_computer(host):
        outside_attempts.append(f"{event} to {host!r}")
        raise OutsideConnection(f"A test tried to reach {host!r}. Free tests use only 127.0.0.1.")


# Python calls an audit hook for every connection, whichever library makes it.
sys.addaudithook(block_outside_connections)


@pytest.fixture(autouse=True)
def no_outside_connections(monkeypatch):
    """Fail the test even if the code under test hides the error."""
    # A proxy on this computer would carry requests outside without being noticed.
    for name in [name for name in os.environ if name.lower().endswith("_proxy")]:
        monkeypatch.delenv(name)
    # A program that a test starts must not find a real key, because it could then make paid calls.
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    outside_attempts.clear()
    yield
    attempts = list(outside_attempts)
    outside_attempts.clear()
    assert not attempts, f"The test tried to leave this computer: {attempts}"


@pytest.fixture(autouse=True)
def empty_home_folder(monkeypatch, tmp_path_factory):
    """Each test has its own home, so it never touches the user's `~/.whodiffit/`."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    own_home.attempts.clear()
    yield home
    attempts = list(own_home.attempts)
    own_home.attempts.clear()
    assert not attempts, f"The test tried to use the real home folder or a scoring case: {attempts}"


@pytest.fixture
def computer_sleeps(monkeypatch):
    """Call it with a number of seconds. Only the clocks that go on during sleep move."""
    real, slept = time.clock_gettime, 0.0

    def sleep(seconds: float) -> None:
        nonlocal slept
        slept += seconds

    monkeypatch.setattr(time, "clock_gettime", lambda clock: real(clock) + slept)
    return sleep
