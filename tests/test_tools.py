"""The tools that whodiffit is built on work on this computer."""

import asyncio
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import httpx2
from mcp import Client
from mcp.server import MCPServer


def test_python_version():
    assert sys.version_info[:2] >= (3, 14)


def test_sqlite_has_full_text_search():
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE VIRTUAL TABLE logs USING fts5(text)")
        db.execute("INSERT INTO logs VALUES ('403 missing permission'), ('200 ok')")
        rows = db.execute("SELECT text FROM logs WHERE logs MATCH 'permission'").fetchall()
    assert rows == [("403 missing permission",)]


def test_httpx2_reaches_a_server_on_this_computer():
    class Reply(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"hello")

        def log_message(self, *args): ...

    with HTTPServer(("127.0.0.1", 0), Reply) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        with httpx2.Client(trust_env=False) as client:
            reply = client.get(f"http://127.0.0.1:{server.server_port}/")
        server.shutdown()
    assert (reply.status_code, reply.text) == (200, "hello")


def test_an_mcp_tool_can_be_called_inside_the_same_process():
    server = MCPServer("test")

    @server.tool()
    def add(a: int, b: int) -> int:
        return a + b

    async def call():
        async with Client(server) as client:
            return await client.call_tool("add", {"a": 1, "b": 2})

    assert asyncio.run(call()).structured_content == {"result": 3}
