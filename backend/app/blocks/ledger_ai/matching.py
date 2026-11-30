"""가맹점명 키워드 매칭. CategoryRule과 기본 키워드 사전이 같은 규칙을 쓴다."""

import re
from collections.abc import Iterable

from app.blocks.ledger_ai.common import normalize_text

_ASCII_ALNUM = "a-z0-9"


def _pattern(keyword: str) -> re.Pattern[str]:
    """정규화된 키워드의 부분 일치 정규식.

    영문·숫자로 시작하거나 끝나는 키워드("cu", "gs25")는 영문·숫자에 붙어 있으면 맞지 않게 해서
    다른 단어 속에 들어 있는 경우("acuvue")를 거른다. 한글은 붙여 쓰는 일이 많아 제한하지 않는다.
    """
    before = rf"(?<![{_ASCII_ALNUM}])" if re.match(rf"[{_ASCII_ALNUM}]", keyword) else ""
    after = rf"(?![{_ASCII_ALNUM}])" if re.search(rf"[{_ASCII_ALNUM}]$", keyword) else ""
    return re.compile(before + re.escape(keyword) + after)


class KeywordMatcher:
    """(키워드, 카테고리) 목록으로 가맹점명의 카테고리를 찾는다.

    가장 긴 키워드가 이기고, 길이가 같으면 먼저 준 항목이 이긴다.
    """

    def __init__(self, entries: Iterable[tuple[str, str]]) -> None:
        normalized = [(normalize_text(keyword), category) for keyword, category in entries]
        usable = [(keyword, category) for keyword, category in normalized if keyword]
        usable.sort(key=lambda entry: len(entry[0]), reverse=True)  # 안정 정렬: 동률은 입력 순서
        self._entries = [(_pattern(keyword), category) for keyword, category in usable]

    def match(self, merchant: str) -> str | None:
        text = normalize_text(merchant)
        for pattern, category in self._entries:
            if pattern.search(text):
                return category
        return None
