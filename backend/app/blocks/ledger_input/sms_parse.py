import re
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.blocks.ledger_input.card_company import CARD_SENDERS, sender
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
from app.schemas.data import DataKey, ParseFailure, TransactionCandidate

WEB_MARKER = re.compile(r"\[\s*Web\s*발신\s*\]", re.I)
# 발신처별로 다른 이용·매입 문구를 공통 승인·취소 문구와 함께 읽는다.
# 키는 card_company.CARD_SENDERS와 정확히 같아야 한다(아래 validate_card_tables가 로드 시점에 검사).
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
    "페이스페이": r"이용\s*취소|이용",
}


def validate_card_tables(senders: Mapping[str, str], events: Mapping[str, str]) -> None:
    """발신 표기 표와 승인 문구 표의 키가 어긋나면 바로 실패시킨다.

    어긋난 채로 두면 문자를 읽는 도중에 KeyError가 나서 그 실행의 모든 문자가 멈춘다.
    """
    only_senders = sorted(senders.keys() - events.keys())
    only_events = sorted(events.keys() - senders.keys())
    if only_senders or only_events:
        raise ValueError(
            "CARD_SENDERS와 CARD_EVENTS의 키가 다릅니다. "
            f"CARD_EVENTS에 없음: {only_senders}, CARD_SENDERS에 없음: {only_events}"
        )


validate_card_tables(CARD_SENDERS, CARD_EVENTS)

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

# 원화 금액이 없는 해외승인용 외화 금액. "22.00 달러", "USD 22.00", "$22.00", "1,200엔" 등.
FOREIGN_NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?"
CURRENCY_CODES = "USD|JPY|EUR|GBP|CNY|AUD|HKD|SGD|VND|THB"
CURRENCY_WORDS = {"달러": "USD", "엔": "JPY", "유로": "EUR", "파운드": "GBP", "위안": "CNY"}
CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "¥": "JPY", "£": "GBP"}
FOREIGN = re.compile(
    rf"(?<![0-9A-Za-z.,:/])(?:(?P<prefix_code>{CURRENCY_CODES})\s*|(?P<symbol>[$€¥£])\s*)"
    rf"(?P<prefix_number>{FOREIGN_NUMBER})(?![0-9]|[.,][0-9])"
    rf"|(?<![0-9A-Za-z.,:/])(?P<suffix_number>{FOREIGN_NUMBER})\s*"
    rf"(?P<suffix_code>{CURRENCY_CODES}|{'|'.join(CURRENCY_WORDS)})(?![0-9A-Za-z가-힣])",
    re.I,
)
COUNTRY = re.compile(r"^\(\s*(?P<code>[A-Za-z]{2})\s*\)\s*")

MASKED_CARD = re.compile(r"^\s*\(?[0-9*]{4,}(?:-[0-9*]{2,})*\)?(?=\s|$|승인|사용|결제|취소|이용)")
# "홍*동(1234)"처럼 이름 바로 뒤에 카드 끝자리가 붙은 경우까지 이름으로 본다.
MASKED_NAME = re.compile(
    r"^\s*(?:[가-힣*]{2,8}\s*님(?=\s|$)|[가-힣]+\*+[가-힣]*(?=\s|$|\([0-9*]{4,}))"
)
INLINE_STATUS = re.compile(r"^(?:[\[(]?(?:해외|국내|체크(?:카드)?)[\])]?\s*)+")
AMOUNT_LABEL = re.compile(
    r"(?:원화\s*(?:환산\s*)?(?:금액)?|환산\s*금액|승인\s*금액|이용\s*금액|"
    r"(?:해외\s*(?:이용\s*)?)?수수료)\s*[:(]?\s*$"
)
CONVERTED_WON = re.compile(r"^(?:원화|환산)")
FEE = re.compile(r"수수료")

MERCHANT_LABEL = re.compile(r"^(?:이용\s*)?(?:가맹점(?:명)?|상호(?:명)?)\s*[:：]?\s*")

# 토스 페이스페이 알림: "1. 26,000원 결제" 줄 + "[Web발신] 페이스페이 (신한은행) · 가맹점" 조각.
HEADLINE = re.compile(
    r"^(?:[0-9]{1,2}\s*[.)]\s*)?(?P<amount>[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\s*원\s*"
    r"(?P<status>(?:승인|결제|사용|이용)\s*취소|승인|결제|사용|이용|취소)(?:\s*완료)?$"
)
PAY_LINE = re.compile(r"^\s*\((?P<account>[^()]+)\)\s*[·・•∙]\s*(?P<merchant>\S.*?)\s*$")
# 알림 끝에 붙는 안내 문구. 파싱 전에 제거한다.
NOTICE = re.compile(r"^(?:이\s*링크를\s*눌러.*|확인하기\s*[>›»]?)$")

# 실패 사유 앞에 붙이는 단계명
STAGE_CARD = "①카드사"
STAGE_STATUS = "②상태"
STAGE_AMOUNT = "③금액"
STAGE_DATE = "④일시"
STAGE_MERCHANT = "⑤가맹점"

ESTIMATED_DATE_MEMO = "일시 추정(붙여넣은 시각)"
DEFAULT_FOREIGN_RATES: dict[str, float] = {"USD": 1450, "EUR": 1550, "JPY": 9.5}

PARSE_FAILURES = DataKey.PARSE_FAILURES

Rate = Annotated[float, Field(gt=0)]


class SmsParseError(ValueError):
    """문자를 읽다가 실패한 단계와 사유. 메시지는 "[④일시] 승인 일시가 올바르지 않습니다." 형식."""

    def __init__(self, stage: str, reason: str) -> None:
        super().__init__(f"[{stage}] {reason}")


class SmsParseConfig(BaseModel):
    """결제 문자 읽기"""

    model_config = ConfigDict(extra="forbid")

    ignore_keywords: list[str] = Field(
        title="무시할 낱말", default_factory=list, description="무시할 문자 키워드"
    )
    default_payment_method: str | None = Field(
        title="기본 결제수단", default=None, description="기본 결제수단"
    )
    foreign_rates: dict[str, Rate] = Field(
        title="외화 환율",
        json_schema_extra={"unit": "원"},
        default_factory=lambda: dict(DEFAULT_FOREIGN_RATES),
        description="외화 추정 환율(원)",
    )

    @field_validator("foreign_rates")
    @classmethod
    def _upper_codes(cls, rates: dict[str, float]) -> dict[str, float]:
        return {code.strip().upper(): rate for code, rate in rates.items()}


def _has_won(lines: list[str]) -> bool:
    return WON.search("\n".join(lines)) is not None


def _join_headlines(chunks: list[list[str]]) -> Iterator[str]:
    """ "금액 + 결제" 줄만 있는 조각은 바로 뒤 조각과 한 건으로 묶는다.

    뒤 조각이 이미 자기 금액을 가진 완결된 문자이면 묶지 않는다(엉뚱한 문자를 삼키지 않기 위해).
    묶을 때는 발신 줄이 맨 앞에 오도록 안내 줄을 뒤로 보낸다.
    """
    carried: list[str] = []
    for lines in chunks:
        only_headlines = all(HEADLINE.match(line) for line in lines)
        if carried and (only_headlines or _has_won(lines)):
            yield "\n".join(carried)
            carried = []
        if only_headlines:
            carried = lines
            continue
        if carried:
            lines = [*lines, *carried]
            carried = []
        elif HEADLINE.match(lines[0]):
            lines = [*lines[1:], lines[0]]
        yield "\n".join(lines)
    if carried:
        yield "\n".join(carried)


def messages(text: str) -> Iterator[str]:
    # 빈 줄과 반복되는 웹발신 표기를 경계로 쓴다. 발신 표기를 생략한 붙여넣기도 처리한다.
    text = WEB_MARKER.sub("\n\n", clean(text))
    chunks: list[list[str]] = []
    current: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if NOTICE.match(line):
            continue
        detected = sender(line)
        new_sender = detected and (
            EVENT_PATTERNS[detected[0]].search(line[detected[1].end() :])
            or detected[1].end() == len(line)
        )
        if current and (not line or new_sender):
            chunks.append(current)
            current = []
        if line:
            current.append(line)
    if current:
        chunks.append(current)
    yield from _join_headlines(chunks)


def _strip_prefix(value: str) -> str:
    for pattern in (INLINE_STATUS, MASKED_CARD, MASKED_NAME):
        value = value.lstrip(" []:")
        if match := pattern.match(value):
            value = value[match.end() :]
    return value


def _strip_identity(line: str) -> str:
    """줄 맨 앞의 마스킹된 이름·카드 식별자를 지운다(이름 뒤에 카드 끝자리가 붙은 경우 포함)."""
    line = line.lstrip(" []:")
    for _ in range(3):
        for pattern in (MASKED_NAME, MASKED_CARD):
            line = pattern.sub("", line, count=1).lstrip(" []:")
    return line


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
    raise SmsParseError(STAGE_MERCHANT, "가맹점명을 찾을 수 없습니다.")


def _won_amount(digits: str) -> int:
    digits = digits.replace(",", "")
    if len(digits.lstrip("+-")) > 15:
        raise SmsParseError(STAGE_AMOUNT, "원화 승인 금액이 범위를 벗어났습니다.")
    return int(digits)


def _occurred_at(body: str, now: datetime) -> tuple[datetime, re.Match[str] | None]:
    """문자에서 일시를 읽는다. 없으면 붙여넣은 시각(now)을 쓰고 span은 None이다."""
    date = SMS_DATE.search(body)
    if date is None:
        return now.astimezone(UTC), None
    try:
        return local_datetime(date, now), date
    except ValueError as exc:
        raise SmsParseError(STAGE_DATE, "승인 일시가 올바르지 않습니다.") from exc


def _format_rate(rate: float) -> str:
    value = Decimal(str(rate)).normalize()
    return f"{int(value):,}" if value == value.to_integral() else f"{value:,f}"


def _foreign_won(number: str, rate: float) -> int:
    won = Decimal(number.replace(",", "")) * Decimal(str(rate))
    return int(won.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _parse_pay_line(
    card: str,
    pay: re.Match[str],
    tail: str,
    now: datetime,
    payment_method: str | None,
) -> TransactionCandidate:
    """ "결제수단 (연결계좌) · 가맹점" 형식. 금액과 상태는 "26,000원 결제" 줄에서 읽는다."""
    other: list[str] = []
    headline = None
    for line in tail.splitlines():
        match = HEADLINE.match(line.strip())
        if match and headline is None:
            headline = match
        else:
            other.append(line)
    if headline is None or EVENT_PATTERNS[card].match(headline["status"]) is None:
        raise SmsParseError(STAGE_STATUS, "금액과 결제 상태가 있는 줄을 찾을 수 없습니다.")
    amount = _won_amount(headline["amount"])
    if CANCELLATION.search(headline["status"]):
        amount = -abs(amount)
    occurred_at, date = _occurred_at("\n".join(other), now)
    return transaction(
        occurred_at,
        amount,
        pay["merchant"],
        TransactionSource.SMS,
        payment_method or f"{card}({pay['account'].strip()})",
        None if date else ESTIMATED_DATE_MEMO,
        occurred_at_estimated=date is None,
    )


def parse_sms(
    text: str,
    now: datetime,
    payment_method: str | None,
    foreign_rates: Mapping[str, float] = DEFAULT_FOREIGN_RATES,
) -> TransactionCandidate:
    first_line, _, tail = text.partition("\n")
    detected = sender(first_line)
    if not detected:
        raise SmsParseError(STAGE_CARD, "지원하는 카드사를 찾을 수 없습니다.")
    card, prefix = detected
    if pay := PAY_LINE.match(first_line[prefix.end() :]):
        return _parse_pay_line(card, pay, tail, now, payment_method)

    body = f"{first_line[prefix.end() :]}\n{tail}"
    # 카드사와 카드 식별자가 있는 머리 부분에서만 승인·취소를 판별한다.
    # "신한체크해외승인"처럼 상태어가 카드사명에 붙어 와도 INLINE_STATUS가 걷어 낸다.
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
        raise SmsParseError(STAGE_STATUS, "카드 승인 또는 취소 문자를 확인할 수 없습니다.")

    body = TOTAL.sub("", "\n".join(lines))

    amounts = []
    for match in WON.finditer(body):
        # 다른 줄의 거래 필드나 가맹점명이 금액 라벨로 해석되지 않도록 같은 줄만 본다.
        start = body.rfind("\n", 0, match.start()) + 1
        label = AMOUNT_LABEL.search(body, start, match.start())
        amounts.append((match, label))
    payable = [(match, label) for match, label in amounts if not label or not FEE.search(label[0])]
    foreign = list(FOREIGN.finditer(body))
    memo_parts: list[str] = []
    amount_estimated = False
    if payable:
        # 문자에 원화 환산 금액이 있으면 외화 금액이 함께 있어도 원화를 쓴다.
        won = next(
            (match for match, label in payable if label and CONVERTED_WON.match(label[0])),
            payable[0][0],
        )
        amount = _won_amount(won["prefix"] or won["suffix"])
    elif foreign:
        first = foreign[0]
        code = (
            first["prefix_code"]
            or CURRENCY_SYMBOLS.get(first["symbol"] or "")
            or CURRENCY_WORDS.get(first["suffix_code"])
            or first["suffix_code"]
        ).upper()
        number = first["prefix_number"] or first["suffix_number"]
        if code not in foreign_rates:
            raise SmsParseError(
                STAGE_AMOUNT, f"환율 설정이 없는 통화입니다({code}). 설정에 환율을 추가해 주세요."
            )
        amount = _foreign_won(number, foreign_rates[code])
        amount_estimated = True
        memo_parts.append(f"{code} {number} · 환율 추정 {_format_rate(foreign_rates[code])}원")
    else:
        raise SmsParseError(STAGE_AMOUNT, "원화 승인 금액을 찾을 수 없습니다.")
    if CANCELLATION.search(status[0]):
        amount = -abs(amount)

    occurred_at, date = _occurred_at(body, now)

    installment = INSTALLMENT.search(body)
    if installment:
        memo_parts.insert(
            0,
            f"할부 {int(installment['months'])}개월" if installment["months"] else installment[0],
        )
    # 거래 필드를 공백으로 지워서 가맹점이 있는 줄과 위치를 유지한다.
    spans = [date.span()] if date else []
    spans.extend(
        (label.start() if label else match.start(), match.end()) for match, label in amounts
    )
    spans.extend(match.span() for match in foreign)
    for start, end in sorted(spans, reverse=True):
        body = f"{body[:start]} {body[end:]}"
    if installment:
        body = INSTALLMENT.sub("", body, count=1)
    cleaned = []
    for line in body.splitlines():
        line = _strip_identity(line)
        if foreign and (country := COUNTRY.match(line)):
            # 해외 가맹점 앞의 국가코드 "(US)"는 가맹점명에서 빼고 메모에 남긴다.
            if amount_estimated:
                memo_parts.append(f"({country['code'].upper()})")
            line = line[country.end() :]
        cleaned.append(line)
    if date is None:
        memo_parts.append(ESTIMATED_DATE_MEMO)
    return transaction(
        occurred_at,
        amount,
        _merchant("\n".join(cleaned)),
        TransactionSource.SMS,
        payment_method or card,
        " · ".join(memo_parts) or None,
        occurred_at_estimated=date is None,
        amount_estimated=amount_estimated,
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
                transactions.append(
                    parse_sms(message, ctx.now, config.default_payment_method, config.foreign_rates)
                )
            except ValueError as exc:
                failures.append({"message_index": index, "reason": str(exc)})
        return {DataKey.TRANSACTIONS: transactions, PARSE_FAILURES: failures}
