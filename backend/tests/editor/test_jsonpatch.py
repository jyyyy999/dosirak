"""JSON Patch(RFC 6902) 적용기 단위 테스트."""

from typing import Any

import pytest

from app.editor.jsonpatch import JsonPatchError, apply_patch, get_value, json_equal

DOC: dict[str, Any] = {"a": {"b": [1, 2, 3], "c~d": 1, "e/f": 2}, "n": None}


def test_original_document_is_not_mutated() -> None:
    before = {"a": [1]}
    after = apply_patch(before, [{"op": "add", "path": "/a/-", "value": 2}])
    assert before == {"a": [1]}
    assert after == {"a": [1, 2]}


@pytest.mark.parametrize(
    ("patch", "expected"),
    [
        ([{"op": "add", "path": "/x", "value": {"k": 1}}], {**DOC, "x": {"k": 1}}),
        (
            [{"op": "add", "path": "/a/b/0", "value": 0}],
            {**DOC, "a": {**DOC["a"], "b": [0, 1, 2, 3]}},
        ),
        (
            [{"op": "add", "path": "/a/b/-", "value": 4}],
            {**DOC, "a": {**DOC["a"], "b": [1, 2, 3, 4]}},
        ),
        ([{"op": "remove", "path": "/n"}], {"a": DOC["a"]}),
        ([{"op": "remove", "path": "/a/b/1"}], {**DOC, "a": {**DOC["a"], "b": [1, 3]}}),
        ([{"op": "replace", "path": "/a/c~0d", "value": 9}], {**DOC, "a": {**DOC["a"], "c~d": 9}}),
        ([{"op": "replace", "path": "/a/e~1f", "value": 8}], {**DOC, "a": {**DOC["a"], "e/f": 8}}),
        (
            [{"op": "move", "from": "/a/b", "path": "/b"}],
            {"a": {"c~d": 1, "e/f": 2}, "n": None, "b": [1, 2, 3]},
        ),
        ([{"op": "copy", "from": "/a/b/0", "path": "/first"}], {**DOC, "first": 1}),
        ([{"op": "test", "path": "/a/b", "value": [1, 2, 3]}], DOC),
        ([{"op": "replace", "path": "", "value": {"z": 1}}], {"z": 1}),
    ],
)
def test_operations(patch: list[dict[str, Any]], expected: Any) -> None:
    assert apply_patch(DOC, patch) == expected


@pytest.mark.parametrize(
    "patch",
    [
        [{"op": "replace", "path": "/missing", "value": 1}],
        [{"op": "remove", "path": "/a/b/3"}],
        [{"op": "add", "path": "/a/b/5", "value": 1}],
        [{"op": "add", "path": "/a/b/01", "value": 1}],
        [{"op": "add", "path": "a", "value": 1}],
        [{"op": "add", "path": "/a/x/y", "value": 1}],
        [{"op": "add", "path": "/x"}],
        [{"op": "move", "from": "/a", "path": "/a/b/c"}],
        [{"op": "copy", "path": "/x"}],
        [{"op": "test", "path": "/a/c~0d", "value": True}],
        [{"op": "jump", "path": "/a"}],
        [{"op": "remove", "path": ""}],
    ],
)
def test_invalid_operations_raise(patch: list[dict[str, Any]]) -> None:
    with pytest.raises(JsonPatchError) as info:
        apply_patch(DOC, patch)
    assert str(info.value).startswith("patch[0]")


def test_patch_is_atomic() -> None:
    with pytest.raises(JsonPatchError) as info:
        apply_patch(DOC, [{"op": "remove", "path": "/n"}, {"op": "remove", "path": "/n"}])
    assert str(info.value).startswith("patch[1]")


def test_get_value_and_json_equal() -> None:
    assert get_value(DOC, "/a/b/2") == 3
    assert json_equal(1, 1.0)
    assert not json_equal(True, 1)
    assert not json_equal({"a": [1]}, {"a": [True]})
    assert json_equal({"a": [1, {"b": None}]}, {"a": [1, {"b": None}]})
