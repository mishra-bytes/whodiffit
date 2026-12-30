"""The block in conftest.py must really fail a test that connects outside."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

CONFTEST = Path(__file__).with_name("conftest.py").read_text()
TESTS = str(Path(__file__).parent)  # where conftest.py finds own_home.py

# 192.0.2.1 is reserved for documentation, so it leads nowhere even without the block.
OUTSIDE = {
    "connect": "socket.create_connection(('192.0.2.1', 80), timeout=1)",
    "connect_ex": "s = socket.socket(); s.settimeout(1); s.connect_ex(('192.0.2.1', 80))",
    # Sent as an event, because some computers have no IPv6.
    "ipv6": "sys.audit('socket.connect', None, ('2001:db8::1', 80, 0, 0))",
    "name_lookup": "socket.getaddrinfo('example.com', 80)",
    "datagram": "socket.socket(type=socket.SOCK_DGRAM).sendto(b'x', ('192.0.2.1', 80))",
    "any_address": "socket.socket().connect(('0.0.0.0', 1))",
    "library": "httpx2.get('http://192.0.2.1/', trust_env=False, timeout=1)",
    "library_with_a_proxy_on_this_computer": "httpx2.get('http://192.0.2.1/', timeout=1)",
}


def run_inner_test(folder: Path, line: str) -> subprocess.CompletedProcess[str]:
    (folder / "conftest.py").write_text(CONFTEST)
    (folder / "test_inner.py").write_text(
        "import socket\nimport sys\nimport httpx2\n\n\ndef test_inner():\n"
        f"    try:\n        {line}\n    except Exception:\n        pass\n"
    )
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(folder)],
        cwd=folder,
        env={**os.environ, "HTTP_PROXY": "http://127.0.0.1:9", "NO_PROXY": "", "PYTHONPATH": TESTS},
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.parametrize("line", OUTSIDE.values(), ids=OUTSIDE.keys())
def test_an_outside_connection_fails_the_test_even_if_the_error_is_hidden(tmp_path, line):
    result = run_inner_test(tmp_path, line)
    assert result.returncode == 1, result.stdout
    assert "tried to leave this computer" in result.stdout


def test_a_connection_to_this_computer_is_allowed(tmp_path):
    line = (
        "server = socket.create_server(('127.0.0.1', 0)); "
        "socket.create_connection(('localhost', server.getsockname()[1])).close()"
    )
    result = run_inner_test(tmp_path, line)
    assert result.returncode == 0, result.stdout
