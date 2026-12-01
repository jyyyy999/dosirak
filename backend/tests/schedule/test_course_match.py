"""과제 공지의 과목명 ↔ 시간표 수업 매칭(순수 함수)."""

import pytest

from app.blocks.schedule.course_match import CourseRef, match_course, normalize_course_name

COURSES = [
    CourseRef(1, "자료구조"),
    CourseRef(2, "운영체제"),
    CourseRef(3, "자료구조"),  # 같은 과목의 두 번째 요일
    CourseRef(4, "데이터베이스 설계"),
    CourseRef(5, "데이터베이스 실습"),
]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("자료구조", 1),  # 같은 과목이 요일별로 두 줄이면 id가 작은 쪽
        ("자료 구조", 1),  # 공백 무시
        (" 운영체제 ", 2),
        ("운영체제(2)", 2),  # 부분 일치: 이름이 서로 다른 후보가 하나뿐
        ("데이터베이스 설계", 4),
        ("데이터베이스", None),  # 설계·실습 둘 다 겹치면 틀린 과목에 붙이지 않는다
        ("물리학", None),
        ("", None),
        (None, None),
        ("   ", None),
    ],
)
def test_match_course(name: str | None, expected: int | None) -> None:
    assert match_course(name, COURSES) == expected


def test_single_char_never_partial_matches() -> None:
    assert match_course("체", COURSES) is None


def test_no_courses() -> None:
    assert match_course("자료구조", []) is None


def test_english_case_insensitive() -> None:
    assert match_course("os", [CourseRef(9, "OS")]) == 9
    assert normalize_course_name("Data-Structures (A)") == "datastructuresa"
