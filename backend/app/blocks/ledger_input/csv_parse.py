import csv
import re
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal, DecimalException
from io import StringIO
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.blocks.ledger_input.card_company import sender
from app.blocks.ledger_input.common import (
    CANCELLATION,
    CLOCK,
    DATE_TIME,
    clean,
    local_datetime,
    transaction,
)
from app.blocks.ledger_input.xlsx import worksheets
from app.config import get_settings
from app.engine.block import SEOUL, Block, RunContext, register_block
from app.models import TransactionSource
from app.schemas.data import DataKey, InputFile, TransactionCandidate

HEADERS = {
    "date": (
        "거래일시",
        "이용일시",
        "승인일시",
        "사용일시",
        "결제일시",
        "이용일자",
        "거래일자",
        "승인일자",
        "이용일",
        "거래일",
        "승인일",
        "사용일자",
        "사용일",
        "결제일자",
        "결제일",
        "매출일자",
        "일자",
        "날짜",
    ),
    "time": ("이용시간", "거래시간", "승인시간", "사용시간", "결제시간", "시간"),
    "amount": (
        "원화환산금액",
        "원화환산액",
        "원화금액",
        "청구금액",
        "결제금액",
        "이용금액",
        "거래금액",
        "승인금액",
        "사용금액",
        "매출금액",
        "금액",
    ),
    "merchant": (
        "가맹점명",
        "이용가맹점",
        "이용가맹점명",
        "가맹점",
        "이용처",
        "사용처",
        "상호명",
        "상호",
    ),
    "status": (
        "승인구분",
        "거래구분",
        "이용구분",
        "승인상태",
        "거래상태",
        "상태",
        "취소여부",
        "구분",
    ),
    "installment": ("할부개월", "할부기간", "할부", "할부개월수", "결제구분"),
    "company": ("카드사", "카드사명", "발급사", "카드명"),
}
REQUIRED = {"date", "amount", "merchant"}
TOTAL = re.compile(r"(?:총\s*)?(?:합계|소계|총계|누계|합산)(?:\s*\(?[0-9,]+\s*건\)?)?")
WON = re.compile(
    r"(?P<number>[+-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?)"
)
COMPACT_DATE = re.compile(r"([0-9]{4})([0-9]{2})([0-9]{2})(.*)")
EXCEL_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?")
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class CsvParseConfig(BaseModel):
    """카드 명세서 읽기"""

    model_config = ConfigDict(extra="forbid")

    card_company: str | None = Field(
        title="카드사", default=None, description="카드사 (비워 두면 자동 감지)"
    )
    encoding: str | None = Field(
        title="파일 글자 형식", default=None, description="문자 인코딩 (비워 두면 자동 감지)"
    )


def _header_key(value: str) -> str:
    value = re.sub(r"\((?:단위\s*:\s*)?(?:원|KRW)\)$|\[원\]$", "", clean(value), flags=re.I)
    return re.sub(r"\s+", "", value)


def _header(row: list[str]) -> dict[str, int]:
    keys = [_header_key(cell) for cell in row]
    return {
        field: keys.index(alias)
        for field, aliases in HEADERS.items()
        if (alias := next((name for name in aliases if name in keys), None)) is not None
    }


def _company(row: list[str]) -> str | None:
    for cell in row:
        if detected := sender(clean(cell)):
            return detected[0]
    return None


def _csv_rows(content: bytes, encoding: str | None) -> Iterator[list[str]]:
    if b"\0" in content:
        raise ValueError("CSV 파일에 올바르지 않은 문자가 있습니다.")
    try:
        if encoding is not None:
            text = content.decode(encoding)
        else:
            try:
                text = content.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = content.decode("cp949")
        stream = StringIO(text.removeprefix("\ufeff"), newline="")
        # 메타데이터보다 실제 컬럼을 먼저 본다. 탭이나 세미콜론으로 구분된 내보내기도 있다.
        delimiters = (",", "\t", ";")
        delimiter = next(
            (
                delimiter
                for delimiter in delimiters
                if any(
                    REQUIRED <= _header(row).keys()
                    for row in csv.reader(
                        StringIO(text.removeprefix("\ufeff"), newline=""), delimiter=delimiter
                    )
                )
            ),
            ",",
        )
        yield from csv.reader(stream, delimiter=delimiter, strict=True)
    except (LookupError, UnicodeError, csv.Error) as exc:
        raise ValueError("CSV 파일의 인코딩 또는 형식을 확인해 주세요.") from exc


def _excel_date(serial: Decimal, date_1904: bool) -> datetime:
    if not 0 <= serial <= 2958465:
        raise ValueError("엑셀 날짜가 범위를 벗어났습니다.")
    if date_1904:
        epoch = datetime(1904, 1, 1, tzinfo=SEOUL)
    else:
        # Excel의 1900년 윤년 호환 규칙. 존재하지 않는 1900-02-29는 건너뛴다.
        epoch = datetime(1899, 12, 31 if serial < 60 else 30, tzinfo=SEOUL)
        if 60 <= serial < 61:
            raise ValueError("유효하지 않은 엑셀 날짜입니다.")
    return epoch + timedelta(seconds=round(serial * 86400))


def _date(value: str, time: str, now: datetime, date_1904: bool | None) -> datetime:
    if compact := COMPACT_DATE.fullmatch(value):
        value = f"{compact[1]}-{compact[2]}-{compact[3]}{compact[4]}"
    if date_1904 is not None and EXCEL_NUMBER.fullmatch(value):
        stamp = _excel_date(Decimal(value), date_1904)
        if time and EXCEL_NUMBER.fullmatch(time):
            fraction = Decimal(time)
            if not 0 <= fraction < 1:
                raise ValueError("엑셀 시간이 범위를 벗어났습니다.")
            stamp = stamp.replace(hour=0, minute=0, second=0) + timedelta(
                seconds=round(fraction * 86400)
            )
        elif time:
            stamp = stamp.replace(hour=0, minute=0, second=0)
            stamp = datetime.combine(
                stamp.date(), datetime.fromisoformat(f"2000-01-01T{time}").time(), tzinfo=SEOUL
            )
        return stamp.astimezone(UTC)
    if re.search(r"(?:Z|[+-][0-9]{2}:[0-9]{2})$", value):
        return datetime.fromisoformat(value).astimezone(UTC)
    match = DATE_TIME.fullmatch(value)
    if match is None:
        raise ValueError("날짜 형식이 올바르지 않습니다.")
    if time and match["hour"] is None:
        if date_1904 is not None and EXCEL_NUMBER.fullmatch(time):
            fraction = Decimal(time)
            if not 0 <= fraction < 1:
                raise ValueError("엑셀 시간이 범위를 벗어났습니다.")
            return local_datetime(match, now) + timedelta(seconds=round(fraction * 86400))
        if not re.fullmatch(CLOCK, time):
            raise ValueError("시간 형식이 올바르지 않습니다.")
        match = DATE_TIME.fullmatch(f"{value} {time}")
        assert match is not None
    return local_datetime(match, now)


def _amount(value: str) -> int:
    value = re.sub(r"^(?:KRW|₩)\s*|\s*(?:원|KRW)$", "", value, flags=re.I)
    if value.startswith("(") and value.endswith(")"):
        value = f"-{value[1:-1].strip()}"
    match = WON.fullmatch(value)
    if not match:
        raise ValueError("원화 금액 형식이 올바르지 않습니다.")
    number = Decimal(match["number"].replace(",", ""))
    if number != number.to_integral_value() or abs(number) >= 10**15:
        raise ValueError("원화 금액은 범위 내의 정수여야 합니다.")
    return int(number)


def _read_rows(
    rows: Iterable[list[str]], now: datetime, company: str | None, date_1904: bool | None = None
) -> list[TransactionCandidate] | None:
    fallback_company = company
    mapping = None
    result = []
    for raw in rows:
        row = [clean(cell) for cell in raw]
        if not any(row):
            continue
        header = _header(row)
        if REQUIRED <= header.keys():
            mapping = header
            continue
        if mapping is None:
            fallback_company = fallback_company or _company(row)
            continue

        cells = {field: row[index] for field, index in mapping.items() if index < len(row)}

        date, merchant = cells.get("date", ""), cells.get("merchant", "")
        if not date or not merchant or TOTAL.fullmatch(date) or TOTAL.fullmatch(merchant):
            continue
        try:
            occurred_at = _date(date, cells.get("time", ""), now, date_1904)
            amount = _amount(cells.get("amount", ""))
        except (ValueError, DecimalException, OverflowError):
            continue
        if CANCELLATION.search(cells.get("status", "")):
            amount = -abs(amount)
        card_cell = cells.get("company", "")
        payment_method = company or _company([card_cell]) or fallback_company or card_cell or None
        memo = cells.get("installment", "")
        if re.fullmatch(r"[0-9]{1,2}", memo):
            months = int(memo)
            memo = f"할부 {months}개월" if months > 1 else "일시불"
        result.append(
            transaction(
                occurred_at, amount, merchant, TransactionSource.CSV, payment_method, memo or None
            )
        )
    return result if mapping is not None else None


def parse_statement(
    file: InputFile, now: datetime, config: CsvParseConfig
) -> list[TransactionCandidate]:
    if not file.content or len(file.content) > get_settings().max_upload_bytes:
        raise ValueError("명세서 파일이 비어 있거나 크기 제한을 초과했습니다.")
    name = file.filename.lower()
    mime = file.content_type.partition(";")[0].strip().lower()
    if name.endswith(".xlsx") or mime == XLSX_MIME:
        found_header = False
        candidates = []
        for rows, date_1904 in worksheets(file.content):
            if (parsed := _read_rows(rows, now, config.card_company, date_1904)) is not None:
                candidates.extend(parsed)
                found_header = True
        if found_header:
            return candidates
    elif name.endswith(".csv") or mime == "text/csv":
        parsed = _read_rows(_csv_rows(file.content, config.encoding), now, config.card_company)
        if parsed is not None:
            return parsed
    else:
        raise ValueError("CSV 또는 XLSX 명세서 파일을 선택해 주세요.")
    raise ValueError("명세서에서 날짜, 금액, 가맹점 열을 찾을 수 없습니다.")


@register_block
class CsvParseBlock(Block[CsvParseConfig]):
    name = "csv_parse"
    description = "카드 이용 명세서의 CSV와 엑셀 파일을 거래 후보로 변환합니다."
    config_schema = CsvParseConfig
    input_keys = (DataKey.STATEMENT_FILE, DataKey.TRANSACTIONS)
    output_keys = (DataKey.TRANSACTIONS,)

    async def run(
        self, ctx: RunContext, data: dict[str, Any], config: CsvParseConfig
    ) -> dict[str, Any]:
        if DataKey.STATEMENT_FILE not in data:
            return {}
        previous = data.get(DataKey.TRANSACTIONS, [])
        file = InputFile.model_validate(data[DataKey.STATEMENT_FILE])
        return {DataKey.TRANSACTIONS: [*previous, *parse_statement(file, ctx.now, config)]}
