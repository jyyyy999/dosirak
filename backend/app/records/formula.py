"""제한된 계산식 파서와 AST 인터프리터. 필드 의존 순서는 스키마별로 캐시한다."""

import math
import operator
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from graphlib import CycleError, TopologicalSorter
from typing import Any
from zoneinfo import ZoneInfo

TOKEN = re.compile(
    r"""\s+|\d+(?:\.\d+)?|[^\W\d_]\w*|'[^'\n]*'|"[^"\n]*"|<=|>=|!=|==|[+*/(),<>=-]"""
)
COMPARE = {
    "=": operator.eq,
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    ">": operator.gt,
    "<=": operator.le,
    ">=": operator.ge,
}
ARITH = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
POWER = {**dict.fromkeys(COMPARE, 1), "+": 2, "-": 2, "*": 3, "/": 3}
ARITY = {
    "if": (3, 3),
    "date_diff": (3, 3),
    "round": (1, 2),
    "weighted_avg": (2, 128),
    **dict.fromkeys(("sum", "avg", "min", "max", "count"), (1, 128)),
}
UNITS = {"분": 60, "시간": 3600, "일": 86400, "minutes": 60, "hours": 3600, "days": 86400}


@dataclass(frozen=True)
class Node:
    op: str
    value: Any = None
    args: tuple["Node", ...] = ()


class Parser:
    def __init__(self, source: str, names: dict[str, str]) -> None:
        self.tokens: list[str] = []
        if len(source) > 1024:
            raise ValueError("계산식은 1024자까지입니다.")
        pos = 0
        while pos < len(source):
            match = TOKEN.match(source, pos)
            if not match:
                raise ValueError("계산식에 허용되지 않는 문자가 있습니다.")
            token = match[0]
            if not token.isspace():
                self.tokens.append(token)
            pos = match.end()
        if len(self.tokens) > 128:
            raise ValueError("계산식이 너무 복잡합니다.")
        self.tokens.append("")
        self.pos = 0
        self.names = names
        self.refs: set[str] = set()

    def take(self, token: str) -> bool:
        if self.tokens[self.pos] != token:
            return False
        self.pos += 1
        return True

    def expression(self, power: int = 0, depth: int = 0) -> Node:
        if depth > 32:
            raise ValueError("계산식의 중첩 깊이는 32단계까지입니다.")
        token = self.tokens[self.pos]
        if not token:
            raise ValueError("계산식에 값이 필요합니다.")
        self.pos += 1
        if token == "(":
            left = self.expression(depth=depth + 1)
            self.close()
        elif token in ("+", "-"):
            left = Node("unary", token, (self.expression(4, depth + 1),))
        elif token[0].isdigit():
            left = Node("literal", number(float(token) if "." in token else int(token)))
        elif token[0] in ("'", '"'):
            left = Node("literal", token[1:-1])
        elif self.take("("):
            if token not in ARITY:
                raise ValueError(f"허용되지 않는 함수입니다: {token}")
            args = [self.expression(depth=depth + 1)]
            while self.take(","):
                args.append(self.expression(depth=depth + 1))
            self.close()
            lo, hi = ARITY[token]
            if not lo <= len(args) <= hi or (token == "weighted_avg" and len(args) % 2):
                raise ValueError(f"{token} 함수의 인수 개수가 올바르지 않습니다.")
            left = Node("call", token, tuple(args))
        elif token in self.names:
            key = self.names[token]
            self.refs.add(key)
            left = Node("field", key)
        elif token in UNITS:
            left = Node("literal", token)
        else:
            raise ValueError(f"계산식에서 알 수 없는 필드입니다: {token}")
        while POWER.get(op := self.tokens[self.pos], -1) >= power:
            self.pos += 1
            left = Node("binary", op, (left, self.expression(POWER[op] + 1, depth + 1)))
        return left

    def close(self) -> None:
        if not self.take(")"):
            raise ValueError("계산식의 닫는 괄호가 필요합니다.")


type Definition = tuple[str, str, str, str | None]


@lru_cache(maxsize=256)
def compile_fields(fields: tuple[Definition, ...]) -> dict[str, Node]:
    keys = {key: key for key, _, _, _ in fields}
    labels: dict[str, list[str]] = {}
    for key, label, _, _ in fields:
        labels.setdefault(label, []).append(key)
    names = {**{label: ids[0] for label, ids in labels.items() if len(ids) == 1}, **keys}
    graph: TopologicalSorter[str] = TopologicalSorter()
    nodes = {}
    for key, _, _, formula in fields:
        if formula is not None:
            parser = Parser(formula, names)
            nodes[key] = parser.expression()
            if parser.tokens[parser.pos]:
                raise ValueError("계산식 끝에 잘못된 문자가 있습니다.")
            graph.add(key, *parser.refs)
    try:
        return {key: nodes[key] for key in graph.static_order() if key in nodes}
    except CycleError as exc:
        raise ValueError("계산 필드에 순환 참조가 있습니다.") from exc


def number(value: Any) -> int | float:
    if type(value) not in (float, int):
        raise ValueError("계산식에 숫자 값이 필요합니다.")
    if (isinstance(value, int) and value.bit_length() > 256) or not math.isfinite(value):
        raise ValueError("계산 결과가 숫자 범위를 벗어났습니다.")
    return value


def evaluate(node: Node, values: Mapping[str, Any]) -> Any:
    name = node.value
    if node.op == "literal":
        return name
    if node.op == "field":
        return values.get(name)
    if node.op == "call" and name == "if":
        condition = evaluate(node.args[0], values)
        if condition is None:
            return None
        if not isinstance(condition, bool):
            raise ValueError("if의 조건은 참 또는 거짓이어야 합니다.")
        return evaluate(node.args[1 if condition else 2], values)
    args = [evaluate(arg, values) for arg in node.args]
    if name == "count":
        return sum(value is not None for value in args)
    if None in args:
        return None
    if node.op == "unary":
        return number(args[0]) * (-1 if name == "-" else 1)
    if node.op == "binary":
        a, b = args
        if name in COMPARE:
            if type(a) is not type(b) and not ({type(a), type(b)} <= {int, float}):
                raise ValueError("같은 타입의 값끼리 비교해야 합니다.")
            return COMPARE[name](a, b)
        if name == "-" and isinstance(a, datetime) and isinstance(b, datetime):
            return (a - b).total_seconds() / 60
        return number(ARITH[name](number(a), number(b)))
    if name == "date_diff":
        a, b, unit = args
        if not isinstance(a, datetime) or not isinstance(b, datetime) or unit not in UNITS:
            raise ValueError("date_diff에는 날짜 두 개와 분·시간·일 단위가 필요합니다.")
        return (a - b).total_seconds() / UNITS[unit]
    nums = [number(v) for v in args]
    if name == "weighted_avg":
        weights = nums[1::2]
        return number(sum(v * w for v, w in zip(nums[::2], weights, strict=True)) / sum(weights))
    if name == "round":
        if len(nums) == 2 and (type(nums[1]) is not int or abs(nums[1]) > 15):
            raise ValueError("round 자릿수는 -15~15 정수여야 합니다.")
        return round(*nums)
    if name == "avg":
        return number(sum(nums) / len(nums))
    return number({"sum": sum, "min": min, "max": max}[name](nums))


def calculate(fields: tuple[Definition, ...], data: Mapping[str, Any]) -> dict[str, Any]:
    nodes = compile_fields(fields)
    result = dict(data)
    if not nodes:
        return result
    values = dict(data)
    for key, _, kind, _ in fields:
        if kind in ("date", "datetime") and values.get(key) is not None:
            parsed = datetime.fromisoformat(values[key])
            values[key] = (
                parsed.replace(tzinfo=ZoneInfo("Asia/Seoul")) if kind == "date" else parsed
            )
    for key, node in nodes.items():
        try:
            value = evaluate(node, values)
        except ZeroDivisionError as exc:
            raise ValueError(f"{key}: 0으로 나눌 수 없습니다.") from exc
        except (TypeError, OverflowError) as exc:
            raise ValueError(f"{key}: 계산식의 값 타입 또는 범위가 올바르지 않습니다.") from exc
        values[key] = value
        result[key] = value.isoformat() if isinstance(value, datetime) else value
    return result
