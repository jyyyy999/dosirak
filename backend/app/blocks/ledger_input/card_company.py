import re

# 카드사별 승인 문구의 발신 표기와 표시용 결제수단. 긴 카드사명을 먼저 검사한다.
CARD_SENDERS = {
    "신한카드": r"신한카드|신한",
    "KB국민카드": r"KB\s*국민(?:카드)?|국민카드|KB카드|KB(?=\s*[(*0-9]|\s*(?:해외|승인|취소))",
    "삼성카드": r"삼성카드|삼성",
    "현대카드": r"현대카드|현대",
    "롯데카드": r"롯데카드|롯데",
    "우리카드": r"우리카드|우리",
    "하나카드": r"하나카드|하나",
    "NH농협카드": r"NH\s*농협(?:\s*카드)?|농협카드|NH카드|농협",
    "BC카드": r"비씨카드|BC카드|비씨|BC",
    "카카오뱅크": r"카카오뱅크(?:\s*(?:체크)?카드)?|카뱅",
    "토스뱅크": r"토스뱅크(?:\s*(?:체크)?카드)?|토스카드",
    # 토스 알림 "결제수단 (연결계좌) · 가맹점". sms_parse.CARD_EVENTS에도 같은 키가 있어야 한다.
    "페이스페이": r"페이스페이",
}
SENDER_PATTERNS = {
    card: re.compile(
        rf"^\s*(?:\[(?:{alias})\]|(?:{alias})"
        r"(?=$|[\s(*0-9:/-]|체크|해외|국내|승인|취소|사용|일시불|이용|결제|부분|매입))",
        re.I,
    )
    for card, alias in CARD_SENDERS.items()
}


def sender(line: str) -> tuple[str, re.Match[str]] | None:
    for card, pattern in SENDER_PATTERNS.items():
        if (match := pattern.match(line)) is not None:
            return card, match
    return None
