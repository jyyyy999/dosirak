"""명세서에 필요한 XLSX 셀 값을 읽는다. 수식은 실행하지 않는다."""

import posixpath
import re
from collections.abc import Iterator
from io import BytesIO
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

SHEET_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
# 압축 파일은 업로드 제한과 별도로 풀린 크기를 검사한다.
MAX_EXPANDED_BYTES = 48 * 1024 * 1024


def _text(element: ElementTree.Element) -> str:
    parts = [element.findtext(f"{SHEET_NS}t", "")]
    parts.extend(run.findtext(f"{SHEET_NS}t", "") for run in element.findall(f"{SHEET_NS}r"))
    return "".join(parts)


def _shared_strings(archive: ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    with archive.open("xl/sharedStrings.xml") as source:
        strings = ElementTree.parse(source).getroot()
    return [_text(entry) for entry in strings.iter(f"{SHEET_NS}si")]


def _sheet_paths(archive: ZipFile, workbook: ElementTree.Element) -> Iterator[str]:
    with archive.open("xl/_rels/workbook.xml.rels") as source:
        relationships = {
            entry.attrib["Id"]: entry.attrib["Target"]
            for entry in ElementTree.parse(source).getroot()
            if entry.get("Type", "").endswith("/worksheet")
            and entry.get("TargetMode") != "External"
        }
    for sheet in workbook.iter(f"{SHEET_NS}sheet"):
        if target := relationships.get(sheet.get(f"{REL_NS}id", "")):
            path = target.lstrip("/") if target.startswith("/") else posixpath.join("xl", target)
            yield posixpath.normpath(path)


def _cell_value(cell: ElementTree.Element, shared: list[str]) -> str:
    kind = cell.get("t")
    if kind == "inlineStr":
        inline = cell.find(f"{SHEET_NS}is")
        return _text(inline) if inline is not None else ""
    value = cell.findtext(f"{SHEET_NS}v", "")
    if kind == "s" and value:
        index = int(value)
        if index < 0 or index >= len(shared):
            raise ValueError("공유 문자열 참조가 올바르지 않습니다.")
        return shared[index]
    if kind in {"b", "e"}:
        return ""
    return value


def _sheet_rows(archive: ZipFile, path: str, shared: list[str]) -> Iterator[list[str]]:
    with archive.open(path) as source:
        sheet_data = None
        for event, element in ElementTree.iterparse(source, events=("start", "end")):
            if event == "start" and element.tag == f"{SHEET_NS}sheetData":
                sheet_data = element
            if event != "end" or element.tag != f"{SHEET_NS}row" or sheet_data is None:
                continue
            row: list[str] = []
            for cell in element.findall(f"{SHEET_NS}c"):
                reference = cell.get("r", "")
                if reference:
                    match = re.fullmatch(r"([A-Z]{1,3})[0-9]+", reference)
                    if not match:
                        raise ValueError("셀 주소가 올바르지 않습니다.")
                    column = 0
                    for letter in match[1]:
                        column = column * 26 + ord(letter) - ord("A") + 1
                    if column > 16384 or column <= len(row):
                        raise ValueError("셀 주소가 올바르지 않습니다.")
                    row.extend([""] * (column - len(row) - 1))
                row.append(_cell_value(cell, shared))
            sheet_data.remove(element)
            yield row


def worksheets(content: bytes) -> Iterator[tuple[Iterator[list[str]], bool]]:
    try:
        with ZipFile(BytesIO(content)) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > MAX_EXPANDED_BYTES:
                raise ValueError("압축 해제한 엑셀 파일이 크기 제한을 초과했습니다.")
            # XLSX에는 DTD가 필요 없으며 엔티티 확장을 허용하지 않는다.
            for entry in archive.infolist():
                if entry.filename.lower().endswith((".xml", ".rels")):
                    xml = archive.read(entry).replace(b"\0", b"")
                    if b"<!DOCTYPE" in xml:
                        raise ValueError("지원하지 않는 엑셀 XML 형식입니다.")
            with archive.open("xl/workbook.xml") as source:
                workbook = ElementTree.parse(source).getroot()
            props = workbook.find(f"{SHEET_NS}workbookPr")
            date_1904 = props is not None and props.get("date1904") in {"1", "true"}
            shared = _shared_strings(archive)
            paths = list(_sheet_paths(archive, workbook))
            if not paths:
                raise ValueError("엑셀에서 워크시트를 찾을 수 없습니다.")
            for path in paths:
                with_rows = _sheet_rows(archive, path, shared)
                try:
                    yield with_rows, date_1904
                finally:
                    with_rows.close()
    except (BadZipFile, ElementTree.ParseError, KeyError, RuntimeError, NotImplementedError) as exc:
        raise ValueError("엑셀 파일을 읽을 수 없습니다.") from exc
