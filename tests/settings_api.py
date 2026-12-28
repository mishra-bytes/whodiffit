"""A small API that only keeps numbers as settings, and a case where only these settings differ."""

import json

from made_up_case import setups
from small_server import SmallServer, reply

STATUS = (
    'status_check = { request = { method = "GET", path = "/v1/operations/{operation}" }, '
    'state_at = "/state", ended = ["done"] }\n'
)
AUDIT = 'audit_log = "Admin page"\n'
# Waiting time, request timeout, and what settles a lost reply
TIMES = {
    "a": (1, 2, "longest_effect_seconds = 12\n" + AUDIT),
    "b": (2, 3, "longest_effect_seconds = 12\n" + AUDIT + STATUS),
    "c": (3, 4, "longest_effect_seconds = 12\n" + AUDIT),
}
MANUAL = """what_to_do = "Give the permission {name}."
how_to_undo = "Remove the permission {name}."
"""


def answer(status: int, body: dict, headers: str = "") -> bytes:
    return reply(json.dumps(body).encode(), f"{status} Made up", headers)


PASSED, FAILED = answer(200, {"orders": []}), answer(403, {"code": "permission_missing"})


def limited(seconds: int) -> bytes:
    return answer(429, {"code": "slow_down"}, f"Retry-After: {seconds}\r\n")


class SettingsApi(SmallServer):
    """Keeps numbers as settings of the two customers. All must be 1 for a pass."""

    def __init__(self, names: str):
        self.values = {"cust-1001": dict.fromkeys(names, 1), "cust-1002": dict.fromkeys(names, 0)}
        self.sent: list[str] = []  # such as `tested`, `check a` or `write a`
        self.tested = lambda values: PASSED if all(values.values()) else FAILED
        self.write = lambda values, name, value: values.__setitem__(name, value)
        super().__init__(self.respond)

    def respond(self):
        head, _, body = self.requests[-1].partition(b"\r\n\r\n")
        method, path, _ = head.split(b"\r\n")[0].decode().split(" ")
        customer, _, name = path.removeprefix("/v1/customers/").partition("/")
        name = name.removeprefix("settings/")
        if path.startswith("/v1/operations/"):
            self.sent.append("status")
            yield answer(200, {"state": "done"})
        elif name == "orders":
            self.sent.append("tested")
            yield self.tested(self.values[customer])
        elif method == "PUT":
            self.sent.append(f"write {name}")
            self.write(self.values[customer], name, json.loads(body)["value"])
            yield answer(200, {})
        else:
            self.sent.append(f"check {name}")
            yield answer(200, {"value": self.values[customer][name]})


class Person:
    """Does what is asked, except for the settings in `refuses`."""

    def __init__(self, api: SettingsApi, refuses: str = ""):
        self.api, self.refuses = api, refuses
        self.approved: list[str] = []  # the approval of each test with a manual change

    def __call__(self, question: str) -> bool:
        if "Please do this now" in question:
            role = "cust-1001" if "in the working setup" in question else "cust-1002"
            name = question.split("the permission ")[1][0]
            self.api.values[role][name] = 1 - self.api.values[role][name]
            return True
        if "May whodiffit run this test" not in question:
            return True
        named = [name for name in "abmnopqrs" if f"check /settings/{name}" in question]
        self.approved.append("".join(named))
        return not set(named) & set(self.refuses)


def settings_case(names: str, groups: tuple[str, ...] = (), times=TIMES, manual="") -> dict:
    """A case where only these settings differ. The user changes those named in `manual`."""
    pair = setups()
    for setup, value in zip(pair, (1, 0), strict=True):
        setup |= {"settings": dict.fromkeys(names, value), "permissions": []}
        setup["request"]["headers"] = {}
    changes = ""
    for name in names:
        wait, timeout, settling = times[name]
        path = f"/v1/customers/{{customer}}/settings/{name}"
        header = ', headers = { idempotency-key = "{operation}" }' if STATUS in settling else ""
        write = f'{{ method = "PUT", path = "{path}", body = {{ value = "{{value}}" }}{header} }}'
        way = f"apply = {write}\nundo = {write}\n"
        kind = "manual" if name in manual else "server"
        for role in ("working", "failing"):
            changes += (
                f'\n[[changes]]\nkind = "{kind}"\npath = "/settings/{name}"\nsetup = "{role}"\n'
                f'check = {{ method = "GET", path = "{path}" }}\nvalue_at = "/value"\n'
                f"{way if kind == 'server' else MANUAL.format(name=name)}{settling}"
                f"wait_seconds = {wait}\ntimeout_seconds = {timeout}\nmost_checks = 1\n"
            )
    listed = [[f"/settings/{name}" for name in group] for group in groups]

    def change(text: str) -> str:
        text = text.replace('unordered = ["/permissions"]\n', f"groups = {json.dumps(listed)}\n")
        text = text.replace('changes_every_run = ["/request/headers/x-sent-at"]\n', "")
        return text[: text.index("[[changes]]")] + changes

    return {"working": pair[0], "failing": pair[1], "change": change}
