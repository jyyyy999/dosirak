import re
from collections.abc import Iterator
from datetime import datetime
from typing import Any, Final, TypedDict

from pydantic import BaseModel, ConfigDict, Field

from app.blocks.ledger_input.card_company import sender
from app.blocks.ledger_input.common import (
    CANCELLATION,
    CLOCK,
    DATE,
    clean,
    local_datetime,
    transaction,
)
from app.engine.block import Block, RunContext, register_block
from app.models import TransactionSource
from app.schemas.data import DataKey, TransactionCandidate

WEB_MARKER = re.compile(r"\[\s*Web\s*발신\s*\]", re.I)
# 발신처별로 다른 이용·매입 문구를 공통 승인·취소 문구와 함께 읽는다.
CARD_EVENTS = {
    "신한카드": r"이용\s*취소|이용",
    "KB국민카드": r"이용\s*취소|이용",
    "삼성카드": r"매입\s*취소",
    "현대카드": r"이용\s*취소|이용",
    "롯데카드": r"이용\s*취소|이용",
    "우리카드": r"이용\s*취소|이용",
    "하나카드": r"이용\s*취소|이용",
    "NH농협카드": r"이용\s*취소|이용",
    "BC카드": r"매입\s*취소|이용\s*취소|이용",
    "카카오뱅크": r"이용\s*취소|이용",
    "토스뱅크": r"이용\s*취소|이용",
}
EVENT_PATTERNS = {
    card: re.compile(
        rf"(?>{extra}|(?:승인|사용|결제|부분)\s*취소|승인|결제|사용|취소|환불)"
        r"(?>\s*완료)?(?!\s*(?:거절|실패|불가|오류|예정))"
    )
    for card, extra in CARD_EVENTS.items()
}
SMS_DATE = re.compile(rf"{DATE}[ \t]+(?:\([월화수목금토일]\)\s*)?{CLOCK}")
AMOUNT_NUMBER = r"[+-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)"
WON = re.compile(
    rf"(?<![0-9.,])(?:(?:KRW\s*|₩\s*)(?P<prefix>{AMOUNT_NUMBER})(?![0-9.,])"
    rf"|(?P<suffix>{AMOUNT_NUMBER})\s*(?:원|KRW))(?![0-9.,])",
    re.I,
)
TOTAL = re.compile(
    r"(?:이용\s*)?(?:누적(?:이용)?(?:금액)?|누계|합계|잔액|이용\s*가능\s*한도)"
    r"\s*[:：]?\s*(?=[₩+0-9-]|KRW).*$",
    re.M | re.I,
)
INSTALLMENT = re.compile(r"(?:할부\s*)?(?P<months>[0-9]{1,2})\s*개월|일시불|할부")
FOREIGN_AMOUNT = re.compile(
    r"(?:\b(?:USD|JPY|EUR|GBP|CNY|AUD|HKD|SGD|VND|THB)\s*|[$€¥]\s*)[0-9][0-9,.]*"
    r"|[0-9][0-9,.]*\s*(?:USD|JPY|EUR|GBP|CNY|AUD|HKD|SGD|VND|THB|달러|엔|유로)\b",
    re.I,
)
MASKED_CARD = re.compile(r"^\s*\(?[0-9*]{4,}(?:-[0-9*]{2,})*\)?(?=\s|$|승인|사용|결제|취소|이용)")
MASKED_NAME = re.compile(r"^\s*(?:[가-힣*]{2,8}\s*님(?=\s|$)|[가-힣]+\*+[가-힣]*(?=\s|$))")
INLINE_STATUS = re.compile(r"^(?:[\[(]?(?:해외|국내|체크(?:카드)?)[\])]?\s*)+")
AMOUNT_LABEL = re.compile(
    r"(?:원화\s*(?:환산\s*)?(?:금액)?|환산\s*금액|승인\s*금액|이용\s*금액|"
    r"(?:해외\s*(?:이용\s*)?)?수수료)\s*[:(]?\s*$"
)
CONVERTED_WON = re.compile(r"^(?:원화|환산)")
FEE = re.compile(r"수수료")

MERCHANT_LABEL = re.compile(r"^(?:이용\s*)?(?:가맹점(?:명)?|상호(?:명)?)\s*[:：]?\s*")

PARSE_FAILURES: Final = "parse_failures"


class ParseFailure(TypedDict):
    message_index: int
    reason: str


class SmsParseConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ignore_keywords: list[str] = Field(default_factory=list, description="무시할 문자 키워드")
    default_payment_method: str | None = Field(default=None, description="기본 결제수단")


def messages(text: str) -> Iterator[str]:
    # 빈 줄과 반복되는 웹발신 표기를 경계로 쓴다. 발신 표기를 생략한 붙여넣기도 처리한다.
    text = WEB_MARKER.sub("\n\n", clean(text))
    current: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        detected = sender(line)
        new_sender = detected and (
            EVENT_PATTERNS[detected[0]].search(line[detected[1].end() :])
            or detected[1].end() == len(line)
        )
        if current and (not line or new_sender):
            yield "\n".join(current)
            current = []
        if line:
            current.append(line)
    if current:
        yield "\n".join(current)


def _strip_prefix(value: str) -> str:
    for pattern in (INLINE_STATUS, MASKED_CARD, MASKED_NAME):
        value = value.lstrip(" []:")
        if match := pattern.match(value):
            value = value[match.end() :]
    return value


def _merchant(body: str) -> str:
    candidates = []
    for line in body.splitlines():
        line = line.strip(" \t[]():|/-")
        label = MERCHANT_LABEL.match(line)
        if label:
            line = line[label.end() :]
        if line and not re.fullmatch(r"[\d*\W]+", line):
            if label:
                return line
            candidates.append(line)
    if candidates:
        return candidates[0]
    raise ValueError("가맹점명을 찾을 수 없습니다.")


def parse_sms(text: str, now: datetime, payment_method: str | None) -> TransactionCandidate:
    first_line, _, tail = text.partition("\n")
    detected = sender(first_line)
    if not detected:
        raise ValueError("지원하는 카드사를 찾을 수 없습니다.")
    card, prefix = detected
    body = f"{first_line[prefix.end() :]}\n{tail}"
    # 카드사와 카드 식별자가 있는 머리 부분에서만 승인·취소를 판별한다.
    lines = body.splitlines()
    for index, line in enumerate(lines):
        prefix_body = _strip_prefix(line).lstrip(" []:")
        if prefix_body:
            status = EVENT_PATTERNS[card].match(prefix_body)
            if status is None:
                break
            lines[index] = prefix_body[status.end() :]
            break
    else:
        status = None
    if status is None:
        raise ValueError("카드 승인 또는 취소 문자를 확인할 수 없습니다.")

    body = TOTAL.sub("", "\n".join(lines))
    date = SMS_DATE.search(body)
    if date is None:
        raise ValueError("승인 일시를 찾을 수 없습니다.")
    try:
        occurred_at = local_datetime(date, now)
    except ValueError as exc:
        raise ValueError("승인 일시가 올바르지 않습니다.") from exc

    amounts = []
    for match in WON.finditer(body):
        # 다른 줄의 거래 필드나 가맹점명이 금액 라벨로 해석되지 않도록 같은 줄만 본다.
        start = body.rfind("\n", 0, match.start()) + 1
        label = AMOUNT_LABEL.search(body, start, match.start())
        amounts.append((match, label))
    payable = [(match, label) for match, label in amounts if not label or not FEE.search(label[0])]
    if not payable:
        raise ValueError("원화 승인 금액을 찾을 수 없습니다.")
    won = next(
        (match for match, label in payable if label and CONVERTED_WON.match(label[0])),
        payable[0][0],
    )
    digits = (won["prefix"] or won["suffix"]).replace(",", "")
    if len(digits.lstrip("+-")) > 15:
        raise ValueError("원화 승인 금액이 범위를 벗어났습니다.")
    amount = int(digits)
    if CANCELLATION.search(status[0]):
        amount = -abs(amount)

    installment = INSTALLMENT.search(body)
    memo = None
    if installment:
        memo = f"할부 {int(installment['months'])}개월" if installment["months"] else installment[0]
    # 거래 필드를 공백으로 지워서 가맹점이 있는 줄과 위치를 유지한다.
    spans = [date.span()]
    spans.extend(
        (label.start() if label else match.start(), match.end()) for match, label in amounts
    )
    for start, end in sorted(spans, reverse=True):
        body = f"{body[:start]} {body[end:]}"
    body = FOREIGN_AMOUNT.sub("", body)
    if installment:
        body = INSTALLMENT.sub("", body, count=1)
    body = "\n".join(
        MASKED_NAME.sub("", MASKED_CARD.sub("", line.lstrip(" []:"))) for line in body.splitlines()
    )
    return transaction(
        occurred_at, amount, _merchant(body), TransactionSource.SMS, payment_method or card, memo
    )


@register_block
class SmsParseBlock(Block[SmsParseConfig]):
    name = "sms_parse"
    description = "카드 승인 문자를 거래 후보로 변환하고 읽지 못한 문자의 순번과 사유를 반환합니다."
    config_schema = SmsParseConfig
    input_keys = (DataKey.SMS_TEXT, DataKey.TRANSACTIONS)
    output_keys = (DataKey.TRANSACTIONS, PARSE_FAILURES)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: SmsParseConfig
    ) -> dict[str, Any]:
        if DataKey.SMS_TEXT not in data:
            return {}
        transactions = list(data.get(DataKey.TRANSACTIONS, []))
        failures: list[ParseFailure] = []
        ignored = [keyword for raw in config.ignore_keywords if (keyword := clean(raw).casefold())]
        for index, message in enumerate(messages(data[DataKey.SMS_TEXT]), start=1):
            if any(keyword in message.casefold() for keyword in ignored):
                continue
            try:
                transactions.append(parse_sms(message, ctx.now, config.default_payment_method))
            except ValueError as exc:
                failures.append({"message_index": index, "reason": str(exc)})
        return {DataKey.TRANSACTIONS: transactions, PARSE_FAILURES: failures}
