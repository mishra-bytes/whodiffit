"""The words of the web page for settings, values and changes (docs/DESIGN.md)."""

import json

import pytest

from whodiffit.web.words import (
    both_ways,
    change_of,
    copied_change,
    named,
    one_way,
    plain,
    settings_of,
)

GONE = object()


def made(*differences: tuple) -> list:
    return settings_of(
        [
            (path, *(None if value is GONE else json.dumps(value) for value in values))
            for path, *values in differences
        ]
    )


def test_a_setting_gets_a_name_that_only_it_has():
    names = [
        (each.name, each.short)
        for each in made(
            ("/request/headers/x-version", "2", "1"),
            ("/request/query/page", "2", "1"),
            ("/settings/page", "2", "1"),
            ("/request/path", "/a", "/b"),
            ("/request/body/a~1b/c", 1, 2),
            ("/settings/x.y", 1, 2),
            ("/settings/x/y", 1, 2),
            ("/permissions/orders.read", "orders.read", GONE),
        )
    ]
    assert names == [
        ("headers.x-version", "x-version"),
        ("query.page", "query.page"),
        ("settings.page", "settings.page"),
        ("path", "path"),
        ("body.a/b.c", "a/b.c"),
        ("/settings/x.y", "/settings/x.y"),
        ("/settings/x/y", "/settings/x/y"),
        ("permissions.orders.read", "orders.read"),
    ]


@pytest.mark.parametrize(
    ("working", "failing", "shown"),
    [
        ("2", "1", ("2", "1")),
        ("1", 1, ('"1"', "1")),  # they look the same without the quotation marks
        ("", "a", ('""', '"a"')),
        ("a ", "a", ('"a "', '"a"')),
        (None, GONE, ("null", None)),
        ("null", 5, ('"null"', "5")),
        ({"a": "ü"}, True, ('{"a": "ü"}', "true")),
        ("x" * 400, "y", (f"{'x' * 300}…", "y")),
    ],
)
def test_two_values_never_look_the_same(working, failing, shown):
    (setting,) = made(("/settings/a", working, failing))
    assert (setting.working, setting.failing) == shown


def test_an_item_of_a_list_is_there_or_not():
    permission, item, other = made(
        ("/permissions/orders.read", "orders.read", GONE),
        ("/settings/list/a", GONE, "a"),
        ("/settings/a", GONE, "b"),
    )
    assert (permission.working, permission.failing) == ("granted", None)
    assert (item.working, item.failing) == (None, "in the list")
    assert (other.failing, other.is_item) == ("b", False)


@pytest.mark.parametrize(
    ("difference", "claim", "change", "copied"),
    [
        (
            ("/request/headers/v", "2", "1"),
            "Changing v to 2 fixes the failing setup. Changing it to 1 breaks the working setup.",
            "v to 2",
            "set to 2",
        ),
        (
            ("/permissions/Orders.read", "Orders.read", GONE),
            "Adding Orders.read fixes the failing setup. Removing it breaks the working setup.",
            "Add Orders.read",
            "add Orders.read",
        ),
        (
            ("/settings/lock", GONE, "on"),
            "Removing lock fixes the failing setup. Adding it breaks the working setup.",
            "Remove lock",
            "remove lock",
        ),
        (
            ("/settings/v", "x" * 41, "1"),
            "Changing v to the value of the working setup fixes the failing setup. "
            "Changing it to 1 breaks the working setup.",
            "v to the value of the working setup",
            f"set to {'x' * 41}",
        ),
    ],
)
def test_one_setting_in_words(difference, claim, change, copied):
    settings = made(difference)
    assert both_ways(settings) == claim
    assert plain(change_of(settings, "working")) == change
    assert copied_change(settings, "working") == copied


def test_several_settings_in_words():
    many = made(*((f"/settings/{name}", 2, 1) for name in "abcde"))
    assert both_ways(many[:2]) == (
        "Changing a and b together fixes the failing setup. "
        "The opposite change breaks the working setup."
    )
    assert plain(named(many[:3])) == "a with b with c"
    assert plain(named(many)) == "a with b and 3 more"
    assert plain(change_of(many[:2], "failing")) == "a to 1, b to 1"
    assert plain(change_of(many, "failing")) == "5 settings together"
    assert copied_change(many[:2], "failing") == "set to 1 and 1"
    assert one_way(many, "break") == (
        "Changing 5 settings together breaks the working setup, but the opposite change does not "
        "fix the failing setup."
    )
    assert one_way(many[:1], "repair") == (
        "Changing a to 2 fixes the failing setup, but the opposite change does not break the "
        "working setup."
    )
