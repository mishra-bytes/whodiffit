"""Stands in for the connection to the AI provider, with replies in the form of its documents."""

import json
from pathlib import Path
from typing import Any

import httpcore2
import own_home  # noqa: F401  (gives a script a temporary home folder)

KEY = "made-up-key-orchid-732"
TEXT = {"type": "text", "text": "I look first."}
USE = {"type": "tool_use", "id": "toolu_1", "name": "compare_setups", "input": {"why": "Look"}}
USED = {"input_tokens": 2_000, "output_tokens": 200}


class Network(httpcore2.NetworkBackend):
    """Stands in for the connection to the provider. Each answer is for one call."""

    def __init__(self, *answers: Any):
        self.answers = list(answers)
        self.calls: list[tuple[str, int]] = []
        self.sent: list[bytes] = []

    def __call__(self, deadline: float) -> Network:
        self.deadline = deadline
        return self

    def connect_tcp(self, host, port, *_: Any, **__: Any) -> httpcore2.NetworkStream:
        self.calls.append((host, port))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        network = self
        self.sent.append(b"")

        class Stream(httpcore2.MockStream):
            def write(self, buffer: bytes, timeout: float | None = None) -> None:
                network.sent[-1] += buffer

        return Stream([answer])

    def request(self, number: int = -1) -> tuple[str, dict[str, Any]]:
        head, _, body = self.sent[number].partition(b"\r\n\r\n")
        return head.decode(), json.loads(body)


def http(body: Any, status: int = 200, *headers: str) -> bytes:
    content = body if isinstance(body, bytes) else json.dumps(body).encode()
    lines = [f"HTTP/1.1 {status} X", f"content-length: {len(content)}", *headers]
    return "\r\n".join(lines).encode() + b"\r\n\r\n" + content


def message(*content: dict, stop: str | None = None, usage: Any = USED, **more: Any) -> bytes:
    asks_for_a_tool = any(block["type"] == "tool_use" for block in content)
    stop = stop or ("tool_use" if asks_for_a_tool else "end_turn")
    known = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5"}
    return http(known | {"content": content, "stop_reason": stop, "usage": usage} | more)


def error(status: int, kind: str = "x", *headers: str, **more: Any) -> bytes:
    content = {"type": "error", "error": {"type": kind, "message": f"RAW {KEY}"} | more}
    return http(content, status, *headers)


def use(name: str, **given: Any) -> bytes:
    return message(USE | {"name": name, "input": given})


def contents(folder: Path) -> dict[str, str]:
    files = sorted(path for path in folder.rglob("*") if path.is_file())
    return {str(path): path.read_bytes().decode("latin-1") for path in files}
