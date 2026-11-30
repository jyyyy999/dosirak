"""JSON Patch(RFC 6902) 적용기. 외부 의존성 없이 add/remove/replace/move/copy/test를 지원한다.

경로는 JSON Pointer(RFC 6901): "/outputs/0/config/monthly_budget", "~1"="/", "~0"="~",
배열 끝에 추가할 때는 "-".
"""

import copy
import re
from collections.abc import Mapping, Sequence
from typing import Any

_INDEX_RE = re.compile(r"^(0|[1-9][0-9]*)$")
_OPS = ("add", "remove", "replace", "move", "copy", "test")


class JsonPatchError(ValueError):
    """패치를 적용할 수 없음. 메시지는 편집기 LLM 재요청과 로그에 쓰인다."""


def parse_pointer(pointer: str) -> list[str]:
    if pointer == "":
        return []
    if not pointer.startswith("/"):
        raise JsonPatchError(f"JSON Pointer는 '/'로 시작해야 합니다: {pointer!r}")
    return [token.replace("~1", "/").replace("~0", "~") for token in pointer[1:].split("/")]


def _list_index(container: list[Any], token: str, pointer: str, *, allow_end: bool) -> int:
    if allow_end and token == "-":
        return len(container)
    if not _INDEX_RE.match(token):
        raise JsonPatchError(f"배열 인덱스가 아닙니다: {pointer!r}")
    index = int(token)
    upper = len(container) if allow_end else len(container) - 1
    if index > upper:
        raise JsonPatchError(f"배열 범위를 벗어났습니다: {pointer!r}")
    return index


def _resolve(doc: Any, tokens: list[str], pointer: str) -> Any:
    node = doc
    for token in tokens:
        if isinstance(node, dict):
            if token not in node:
                raise JsonPatchError(f"경로가 없습니다: {pointer!r}")
            node = node[token]
        elif isinstance(node, list):
            node = node[_list_index(node, token, pointer, allow_end=False)]
        else:
            raise JsonPatchError(f"경로가 없습니다: {pointer!r}")
    return node


def get_value(doc: Any, pointer: str) -> Any:
    return _resolve(doc, parse_pointer(pointer), pointer)


def _add(doc: Any, pointer: str, value: Any) -> Any:
    tokens = parse_pointer(pointer)
    if not tokens:
        return value
    parent = _resolve(doc, tokens[:-1], pointer)
    last = tokens[-1]
    if isinstance(parent, dict):
        parent[last] = value
    elif isinstance(parent, list):
        parent.insert(_list_index(parent, last, pointer, allow_end=True), value)
    else:
        raise JsonPatchError(f"값을 넣을 수 없는 경로입니다: {pointer!r}")
    return doc


def _remove(doc: Any, pointer: str) -> tuple[Any, Any]:
    tokens = parse_pointer(pointer)
    if not tokens:
        raise JsonPatchError("문서 전체는 지울 수 없습니다.")
    parent = _resolve(doc, tokens[:-1], pointer)
    last = tokens[-1]
    if isinstance(parent, dict):
        if last not in parent:
            raise JsonPatchError(f"경로가 없습니다: {pointer!r}")
        return doc, parent.pop(last)
    if isinstance(parent, list):
        return doc, parent.pop(_list_index(parent, last, pointer, allow_end=False))
    raise JsonPatchError(f"경로가 없습니다: {pointer!r}")


def _replace(doc: Any, pointer: str, value: Any) -> Any:
    tokens = parse_pointer(pointer)
    if not tokens:
        return value
    parent = _resolve(doc, tokens[:-1], pointer)
    last = tokens[-1]
    if isinstance(parent, dict):
        if last not in parent:
            raise JsonPatchError(f"경로가 없습니다: {pointer!r}")
        parent[last] = value
    elif isinstance(parent, list):
        parent[_list_index(parent, last, pointer, allow_end=False)] = value
    else:
        raise JsonPatchError(f"경로가 없습니다: {pointer!r}")
    return doc


def json_equal(a: Any, b: Any) -> bool:
    """JSON 값 비교. Python과 달리 true와 1을 다르게 본다."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(json_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(json_equal(x, y) for x, y in zip(a, b, strict=True))
    return type(a) is type(b) and a == b


def _member(operation: Mapping[str, Any], name: str, index: int) -> Any:
    if name not in operation:
        raise JsonPatchError(f"patch[{index}]: '{name}'가 없습니다.")
    return operation[name]


def apply_patch(doc: Any, patch: Sequence[Mapping[str, Any]]) -> Any:
    """패치를 적용한 새 문서를 돌려준다. 원본은 바꾸지 않는다. 하나라도 실패하면 JsonPatchError."""
    result = copy.deepcopy(doc)
    for index, operation in enumerate(patch):
        op = operation.get("op")
        if op not in _OPS:
            raise JsonPatchError(f"patch[{index}]: 지원하지 않는 op입니다: {op!r}")
        path = _member(operation, "path", index)
        if not isinstance(path, str):
            raise JsonPatchError(f"patch[{index}]: path는 문자열이어야 합니다.")
        try:
            if op == "add":
                result = _add(result, path, copy.deepcopy(_member(operation, "value", index)))
            elif op == "remove":
                result, _ = _remove(result, path)
            elif op == "replace":
                result = _replace(result, path, copy.deepcopy(_member(operation, "value", index)))
            elif op in ("move", "copy"):
                source = _member(operation, "from", index)
                if not isinstance(source, str):
                    raise JsonPatchError("from은 문자열이어야 합니다.")
                if op == "move":
                    if path != source and path.startswith(f"{source}/"):
                        raise JsonPatchError(f"자기 하위 경로로는 옮길 수 없습니다: {path!r}")
                    result, value = _remove(result, source)
                else:
                    value = copy.deepcopy(get_value(result, source))
                result = _add(result, path, value)
            else:  # test
                expected = _member(operation, "value", index)
                if not json_equal(get_value(result, path), expected):
                    raise JsonPatchError(f"test 실패: {path!r}의 값이 {expected!r}가 아닙니다.")
        except JsonPatchError as exc:
            message = str(exc)
            if message.startswith("patch["):
                raise
            raise JsonPatchError(f"patch[{index}] ({op} {path}): {message}") from None
    return result
