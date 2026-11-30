from datetime import UTC, datetime
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from sqlalchemy.orm import Session

from app.blocks import load_blocks
from app.blocks.ledger_input.csv_parse import XLSX_MIME, CsvParseConfig, parse_statement
from app.engine.block import RunContext, get_block
from app.models import TransactionSource
from app.schemas.data import DataKey, InputFile, TransactionCandidate

NOW = datetime(2027, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize("encoding", ["cp949", "utf-8", "utf-8-sig"])
async def test_csv_encodings_preamble_total_and_existing_transactions(encoding: str) -> None:
    text = (
        "신한카드 이용 명세서\r\n"
        "조회 기간,2026-12-01 ~ 2026-12-31\r\n"
        "\r\n"
        "번호, 이용 일자 ,가맹점명,이용금액(원),거래구분,할부개월,이용시간\r\n"
        '1,20261231,"견본, 상점","12,300",승인,3,23:58:42\r\n'
        "2,2026.12.31,두번째 가게,3000,승인취소,0,18:00\r\n"
        "3,2026.12.31,합계,9300,,,\r\n"
        ",합계 (2건),,9300,,,\r\n"
        "4,2026.12.31,읽을 수 없는 금액,3.50,,,\r\n"
    )
    file = InputFile(filename="이용.csv", content_type="text/csv", content=text.encode(encoding))
    old = TransactionCandidate(
        occurred_at=NOW, amount=1, merchant="이전 거래", source=TransactionSource.SMS
    )
    data = {DataKey.STATEMENT_FILE: file, DataKey.TRANSACTIONS: [old]}
    load_blocks()
    block = get_block("csv_parse")
    with Session() as db:
        ctx = RunContext(1, db, None, NOW)
        assert await block.run(ctx, {}, CsvParseConfig()) == {}
        output = await block.run(ctx, data, CsvParseConfig())
    previous, first, second = output[DataKey.TRANSACTIONS]
    assert previous is old
    assert data[DataKey.TRANSACTIONS] == [old]
    assert first.merchant == "견본, 상점"
    assert first.memo == "할부 3개월"
    assert first.occurred_at == datetime(2026, 12, 31, 14, 58, 42, tzinfo=UTC)
    assert first.source is TransactionSource.CSV
    assert first.payment_method == second.payment_method == "신한카드"
    assert first.amount == 12300
    assert second.amount == -3000


def test_csv_config_and_header_precedence() -> None:
    text = (
        "거래일시;카드사명;상호명;이용금액;결제금액;원화 환산 금액\n"
        "2026-12-31T11:00:15+09:00;현대;견본 상점;56;89;1,234원\n"
    )
    file = InputFile(filename="이용.csv", content_type="text/csv", content=text.encode("cp949"))
    results = parse_statement(file, NOW, CsvParseConfig(encoding="cp949", card_company="업무용"))
    assert results[0].amount == 1234
    assert results[0].payment_method == "업무용"
    assert results[0].occurred_at == datetime(2026, 12, 31, 2, 0, 15, tzinfo=UTC)
    assert parse_statement(file, NOW, CsvParseConfig())[0].payment_method == "현대카드"
    with pytest.raises(ValueError, match="인코딩"):
        parse_statement(file, NOW, CsvParseConfig(encoding="utf-8"))


SHEET_NAMESPACE = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NAMESPACE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def workbook(*, entity: bool = False, date_1904: bool = False) -> bytes:
    output = BytesIO()
    serial = (
        NOW.date()
        - datetime(
            1904 if date_1904 else 1899, 1 if date_1904 else 12, 1 if date_1904 else 30
        ).date()
    ).days
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{SHEET_NAMESPACE}" xmlns:r="{REL_NAMESPACE}">'
            f'<workbookPr date1904="{int(date_1904)}"/><sheets>'
            '<sheet name="표지" sheetId="1" r:id="a"/>'
            '<sheet name="이용 내역" sheetId="2" r:id="b"/></sheets></workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            f'<Relationships><Relationship Id="a" Type="{REL_NAMESPACE}/worksheet"'
            f' Target="worksheets/sheet1.xml"/><Relationship Id="b"'
            f' Type="{REL_NAMESPACE}/worksheet" Target="/xl/worksheets/sheet2.xml"/>'
            "</Relationships>",
        )
        archive.writestr(
            "xl/sharedStrings.xml",
            f'<sst xmlns="{SHEET_NAMESPACE}">'
            "<si><r><t>이용</t></r><r><t>일자</t></r></si><si><t>가맹점명</t></si>"
            "</sst>",
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns="{SHEET_NAMESPACE}"><sheetData/></worksheet>',
        )
        xml = '<!DOCTYPE worksheet [<!ENTITY fake "샘플">]>' if entity else ""
        archive.writestr(
            "xl/worksheets/sheet2.xml",
            xml + f'<worksheet xmlns="{SHEET_NAMESPACE}"><sheetData>'
            '<row r="1"><c r="A1" t="inlineStr"><is><t>삼성카드 내역</t></is></c></row>'
            '<row r="3"><c r="A3" t="s"><v>0</v></c><c r="C3" t="s"><v>1</v></c>'
            '<c r="D3" t="inlineStr"><is><t>결제금액</t></is></c>'
            '<c r="E3" t="inlineStr"><is><t>이용시간</t></is></c></row>'
            f'<row r="4"><c r="A4"><v>{serial}</v></c>'
            '<c r="C4" t="inlineStr"><is><t>샘플가게</t></is></c>'
            '<c r="D4"><f>SUM(123,456)</f><v>579</v></c><c r="E4"><v>0.25</v></c></row>'
            '<row r="5"><c r="A5" t="inlineStr"><is><t>합계</t></is></c><c r="D5"><v>579</v></c>'
            "</row></sheetData></worksheet>",
        )
    return output.getvalue()


@pytest.mark.parametrize("date_1904", [False, True])
def test_xlsx_multiple_sheets_sparse_cells_and_numeric_date(date_1904: bool) -> None:
    file = InputFile(
        filename="명세서.xlsx", content_type=XLSX_MIME, content=workbook(date_1904=date_1904)
    )
    (candidate,) = parse_statement(file, NOW, CsvParseConfig())
    assert candidate.amount == 579
    assert candidate.merchant == "샘플가게"
    assert candidate.payment_method == "삼성카드"
    assert candidate.occurred_at == datetime(2026, 12, 31, 21, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("filename", "mime", "content", "error"),
    [
        ("내역.csv", "text/csv", b"not a statement", "열을 찾을 수 없습니다"),
        ("내역.csv", "text/csv", b"", "비어 있거나"),
        ("내역.pdf", "application/pdf", b"%PDF", "CSV 또는 XLSX"),
        ("내역.xlsx", XLSX_MIME, b"invalid zip", "엑셀 파일을 읽을 수 없습니다"),
        ("내역.xlsx", XLSX_MIME, workbook(entity=True), "엑셀 XML 형식"),
    ],
)
def test_invalid_statement(filename: str, mime: str, content: bytes, error: str) -> None:
    file = InputFile(filename=filename, content_type=mime, content=content)
    with pytest.raises(ValueError, match=error):
        parse_statement(file, NOW, CsvParseConfig())
