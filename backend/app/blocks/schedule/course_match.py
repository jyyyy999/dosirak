"""과제 공지의 과목명을 시간표의 Course와 맞춘다. DB를 읽지 않는 순수 함수만 둔다."""

import re
from collections.abc import Sequence
from typing import NamedTuple

MIN_PARTIAL_CHARS = 2  # 한 글자짜리 과목명("물")이 아무 과목에나 붙는 것을 막는다.

_IGNORED = re.compile(r"[\s\-_·.,()\[\]/]+")


class CourseRef(NamedTuple):
    id: int
    name: str


def normalize_course_name(name: str) -> str:
    """공백·구분 기호를 없애고 소문자로 맞춘다. '자료 구조 (2)' → '자료구조2'."""
    return _IGNORED.sub("", name).casefold()


def match_course(name: str | None, courses: Sequence[CourseRef]) -> int | None:
    """과목명에 맞는 Course id. 못 찾거나 애매하면 None(미분류).

    1) 정규화한 이름이 같은 수업. 같은 과목이 요일별로 여러 줄이면 id가 가장 작은 것.
    2) 없으면, 한쪽 이름이 다른 쪽에 포함되는 수업이 '이름이 서로 다른 하나'일 때만(부분 일치).
       후보가 둘 이상이면 틀린 과목에 붙이느니 미분류로 둔다.
    """
    if not name:
        return None
    wanted = normalize_course_name(name)
    if not wanted:
        return None
    exact = [c.id for c in courses if normalize_course_name(c.name) == wanted]
    if exact:
        return min(exact)
    partial: dict[str, list[int]] = {}
    for course in courses:
        other = normalize_course_name(course.name)
        if min(len(other), len(wanted)) < MIN_PARTIAL_CHARS:
            continue
        if wanted in other or other in wanted:
            partial.setdefault(other, []).append(course.id)
    if len(partial) == 1:
        return min(next(iter(partial.values())))
    return None
