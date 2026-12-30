"""Starts the practice API: `python -m practice_api fault.toml requests.jsonl`.

The first line it prints is its port. After that, standard input and output are the private control
pipe: one JSON line changes one setting, as a user would in an admin page. Only the program that
started this one holds the other end. When that program closes the pipe or ends, this one stops.
"""

import json
import socket
import sys
from contextlib import suppress
from pathlib import Path
from threading import Thread

import uvicorn

from practice_api.fault_file import load_fault
from practice_api.shop import create_shop


def main() -> None:
    fault_file, log_file = map(Path, sys.argv[1:])
    fault = load_fault(fault_file)
    settings = fault.server_settings()
    server = uvicorn.Server(
        uvicorn.Config(
            create_shop(fault, settings, log_file),
            log_level="warning",
            # The same requests must always give the same replies.
            date_header=False,
            server_header=False,
            timeout_graceful_shutdown=1,
        )
    )

    def follow_control_pipe() -> None:
        for line in sys.stdin:
            order = json.loads(line)
            known = settings.get(order["customer"], {})
            if done := order["setting"] in known:
                known[order["setting"]] = order["value"]
            print(json.dumps({"done": done}), flush=True)
        server.should_exit = True

    with socket.create_server(("127.0.0.1", 0)) as listener:
        print(listener.getsockname()[1], flush=True)
        Thread(target=follow_control_pipe, daemon=True).start()
        server.run(sockets=[listener])


with suppress(KeyboardInterrupt):  # Ctrl-C is how a person stops it
    main()
