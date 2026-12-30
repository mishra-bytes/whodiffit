"""Finding and grouping the differences: F3, and docs/TEST_ENGINE.md section 2."""

import itertools

import pytest
from made_up_case import CASE, setups, write_case
from started_case import with_change

from whodiffit.case import CaseError, load_case
from whodiffit.compare import (
    MISSING,
    Difference,
    compare_setups,
    differences_between,
    find,
    make_units,
    names_in,
    pointer,
    same,
)


def compared(tmp_path, case=CASE, working=None, failing=None):
    return compare_setups(load_case(write_case(tmp_path / "case", case, working, failing)))


def paths(found):
    return [each[0] if isinstance(each, tuple) else each.path for each in found]


# --- Values


@pytest.mark.covers("TE-21")
def test_values_of_different_types_are_different():
    values = [1, 1.0, "1", True, "true", None, "null", "", 0, False, [], {}, MISSING]
    for first, second in itertools.product(values, repeat=2):
        assert same(first, second) == (first is second), (first, second)
        documents = ({} if value is MISSING else {"a": value} for value in (first, second))
        assert bool(differences_between(*documents)) == (first is not second)


@pytest.mark.covers("TE-21")
def test_missing_null_and_empty_are_three_values():
    assert differences_between({"a": None}, {}) == [("/a", None, MISSING)]
    assert differences_between({"a": None}, {"a": ""}) == [("/a", None, "")]
    assert differences_between({}, {"a": ""}) == [("/a", MISSING, "")]


@pytest.mark.covers("TE-21")
def test_an_added_item_makes_an_ordered_list_one_difference():
    assert differences_between({"a": [1, 2]}, {"a": [0, 1, 2]}) == [("/a", [1, 2], [0, 1, 2])]
    assert differences_between({"a": [1, {"b": 2}]}, {"a": [1, {"b": 3}]}) == [("/a/1/b", 2, 3)]


@pytest.mark.covers("TE-21")
def test_an_unordered_list_is_compared_by_its_items():
    def items(first, second):
        return differences_between({"p": first}, {"p": second}, frozenset({"/p"}))

    assert items(["read", "write"], ["write", "read"]) == []
    assert items(["read", "write"], ["read"]) == [("/p/write", "write", MISSING)]
    assert items(["a", "a"], ["a"]) == [("/p/a", ["a", "a"], "a")]
    assert paths(items([1, "1", True], ["json:1"])) == [
        "/p/1",
        '/p/json:"json:1"',
        "/p/json:1",
        "/p/json:true",
    ]


@pytest.mark.covers("TE-21")
def test_header_names_ignore_capitals_and_header_values_do_not(tmp_path):
    working, failing = setups()
    working["request"]["headers"] = {"X-Mode": "Fast", "X-Same": "a"}
    failing["request"]["headers"] = {"x-mode": "fast", "x-same": "a"}
    case = CASE.replace("/request/headers/x-api-version", "/request/headers/x-mode")
    case = case.replace('changes_every_run = ["/request/headers/x-sent-at"]', "")
    found = compared(tmp_path, case, working, failing)
    assert [each.path for each in found if each.path.startswith("/request")] == [
        "/request/headers/x-mode"
    ]


def test_a_path_with_special_characters_is_a_correct_json_pointer():
    document = {"a/b": {"c~d": 1}}
    ((path, _, _),) = differences_between(document, {"a/b": {"c~d": 2}})
    assert path == "/a~1b/c~0d" == pointer(names_in(path))
    assert find(document, path) == 1


# --- The whole comparison


def test_f3_every_planted_difference_is_listed_with_its_type(tmp_path):
    found = {each.path: each for each in compared(tmp_path)}
    types = {path: (each.type_in_working, each.type_in_failing) for path, each in found.items()}
    assert types == {
        "/permissions/write": ("not testable", "manual"),
        "/request/headers/x-api-version": ("automatic", "automatic"),
        "/request/headers/x-sent-at": ("not testable", "not testable"),
        "/settings/region": ("not testable", "automatic"),
    }
    assert found["/settings/region"].working == "eu"
    assert found["/settings/region"].failing == "us"


def test_a_time_or_token_expiry_that_changes_every_run_stays_visible_and_testable(tmp_path):
    working, failing = setups()
    working["request"]["headers"]["x-token-expires"] = "2030-01-01T00:00:00Z"
    failing["request"]["headers"]["x-token-expires"] = "2020-01-01T00:00:00Z"
    path = "/request/headers/x-token-expires"
    case = CASE.replace('_run = ["', f'_run = ["{path}", "')
    case += f'\n[[changes]]\nkind = "request"\npath = "{path}"\n'
    found = {each.path: each for each in compared(tmp_path, case, working, failing)}
    assert found[path].changes_every_run
    assert found[path].type_in_failing == "automatic"
    assert not found["/settings/region"].changes_every_run


def test_a_change_that_needs_a_new_credential_needs_the_user(tmp_path):
    (region,) = [
        each
        for each in compared(tmp_path, with_change(new_credential=True)(CASE))
        if each.path == "/settings/region"
    ]
    assert region.type_in_failing == "manual"


def test_differences_in_the_responses_are_not_causes(tmp_path):
    assert all(not each.path.startswith("/response") for each in compared(tmp_path))


def test_the_slot_for_the_customer_is_not_a_difference(tmp_path):
    assert "/request/path" not in paths(compared(tmp_path))


def test_a_change_cannot_copy_one_customers_id_into_the_other_request(tmp_path):
    working, failing = setups()
    working["request"]["headers"]["X-Api-Version"] = "for cust-1001"
    with pytest.raises(CaseError, match="Write {customer}"):
        compared(tmp_path, working=working, failing=failing)


@pytest.mark.parametrize("name", ["changes_every_run", "groups"])
def test_a_path_that_is_in_neither_setup_is_refused(tmp_path, name):
    if name == "groups":
        case = 'groups = [["/settings/region", "/settings/unknown"]]\n' + CASE.lstrip()
    else:
        case = CASE.replace("/request/headers/x-sent-at", "/request/headers/unknown")
    with pytest.raises(CaseError, match="in neither setup"):
        compared(tmp_path, case)


def test_a_group_may_name_a_setting_that_is_the_same_in_both(tmp_path):
    case = 'groups = [["/settings/region", "/settings/currency", "/permissions/read"]]\n' + CASE
    found = compared(tmp_path, case)
    units = make_units(found, [["/settings/region", "/settings/currency", "/permissions/read"]])
    assert [paths(unit.differences) for unit in units][-1] == ["/settings/region"]


# --- Groups


def made_up(*names, **types):
    return [
        Difference(f"/settings/{name}", 1, 2, False, *types.get(name, ("automatic",) * 2))
        for name in names
    ]


def group_names(differences, groups):
    groups = [[f"/settings/{name}" for name in group] for group in groups]
    return [
        "".join(difference.path[-1] for difference in unit.differences)
        for unit in make_units(differences, groups)
    ]


def test_linked_settings_become_one_unit():
    assert group_names(made_up(*"abcd"), ["ca"]) == ["ca", "b", "d"]


@pytest.mark.covers("TE-19")
def test_groups_that_overlap_are_merged_the_same_way_every_time():
    groups = ["bc", "ab", "de", "fd"]
    results = {
        tuple(group_names(made_up(*differences), order))
        for order in itertools.permutations(groups)
        for differences in ("abcdefg", "gfedcba")
    }
    assert results == {("abc", "fde", "g")}


@pytest.mark.covers("TE-19")
def test_groups_are_also_linked_by_a_setting_that_is_the_same_in_both():
    """`s` needs no change. The groups share it, so they are one, in the order that it gives."""
    assert group_names(made_up(*"abc"), ["bs", "sa"]) == ["ba", "c"]


def test_groups_that_disagree_about_the_order_are_refused():
    with pytest.raises(CaseError, match="opposite orders"):
        group_names(made_up(*"abc"), ["ab", "bca"])


@pytest.mark.parametrize(
    ("types", "expected"),
    [
        (["automatic", "automatic"], "automatic"),
        (["automatic", "manual"], "manual"),
        (["manual", "not testable"], "not testable"),
        (["automatic", "not testable"], "not testable"),
    ],
)
def test_a_group_has_the_type_of_its_hardest_setting(types, expected):
    differences = made_up(*"ab", a=("automatic", types[0]), b=("automatic", types[1]))
    (unit,) = make_units(differences, [["/settings/a", "/settings/b"]])
    assert (unit.type_in("working"), unit.type_in("failing")) == ("automatic", expected)
