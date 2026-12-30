"""Small servers on this computer that send back exactly the bytes a test wants."""

import socket
import ssl
import subprocess
from collections.abc import Callable, Iterable
from pathlib import Path
from threading import Thread

import own_home  # noqa: F401  (gives a script a temporary home folder)

type Reply = bytes | Callable[[], Iterable[bytes]]


def reply(body: bytes = b"{}", status: str = "200 OK", headers: str = "") -> bytes:
    head = f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\n{headers}"
    return f"{head}Content-Length: {len(body)}\r\n\r\n".encode() + body


class SmallServer:
    """Answers each connection with the next reply, and the last one again after that."""

    def __init__(self, *replies: Reply, certificate: Path | None = None):
        self.replies = list(replies) or [reply()]
        self.connections = 0
        self.requests: list[bytes] = []  # complete requests, exactly as they arrived
        self._certificate = certificate
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port = self._listener.getsockname()[1]
        self.address = f"{'https' if certificate else 'http'}://127.0.0.1:{self.port}"
        Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                connection, _ = self._listener.accept()
            except OSError:
                return  # the test is over
            self.connections += 1
            try:
                self._answer(connection)
            except OSError:
                pass  # the program closed the connection, which many tests want
            finally:
                connection.close()

    def _answer(self, connection: socket.socket) -> None:
        connection.settimeout(5)
        if self._certificate:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(self._certificate, self._certificate.with_suffix(".key"))
            connection = context.wrap_socket(connection, server_side=True)
        data = b""
        while b"\r\n\r\n" not in data:
            if not (part := connection.recv(65536)):
                return
            data += part
        head, _, body = data.partition(b"\r\n\r\n")
        lengths = [
            line for line in head.split(b"\r\n") if line.lower().startswith(b"content-length:")
        ]
        length = int(lengths[0].partition(b":")[2]) if lengths else 0
        while len(body) < length:
            body += connection.recv(65536)
        self.requests.append(head + b"\r\n\r\n" + body)
        answer = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        for part in [answer] if isinstance(answer, bytes) else answer():
            connection.sendall(part)
        if self._certificate:
            connection.unwrap()

    def __enter__(self) -> SmallServer:
        return self

    def __exit__(self, *_) -> None:
        self._listener.close()


def make_certificate(folder: Path, host: str, name: str = "server", expired: bool = False) -> Path:
    """A self-signed certificate. Its key is beside it and is thrown away with the test."""
    file = folder / f"{name}.pem"
    dates = ["-not_before", "20200101000000Z", "-not_after", "20200201000000Z"]
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes"]
        + ["-keyout", file.with_suffix(".key"), "-out", file]
        + ["-subj", f"/O=Made-up {name}/CN={host}", "-addext", f"subjectAltName=DNS:{host}"]
        + (dates if expired else ["-days", "30"]),
        check=True,
        capture_output=True,
    )
    return file
