"""Read PAO case inventory workbooks without altering the supplied file."""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterable
from html.parser import HTMLParser
from typing import Any


MAX_WORKBOOK_BYTES = 15 * 1024 * 1024
MAX_UNCOMPRESSED_XLSX_BYTES = 100 * 1024 * 1024
MAX_ZIP_ENTRIES = 200
MAX_WORKBOOK_SHEETS = 20
MAX_WORKBOOK_ROWS = 20_000
MAX_WORKBOOK_COLS = 100
MAX_HTML_SPAN = 64
MAX_HTML_CELLS = 500_000
_ROW_LIMIT_MESSAGE = "Workbook exceeds the {:,}-row limit."
VALID_CIVIL_NATURES = frozenset({"Criminal", "Administrative", "Civil", "Labor", "Appeal"})


def is_valid_import_nature_of_case(case_type: str, value: Any) -> bool:
    """Nature of Case is part of Civil intake; Criminal intake no longer collects it."""
    if case_type == "Criminal":
        return True
    return str(value or "").strip() in VALID_CIVIL_NATURES

HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "control_no": ("CONTROL NUMBER", "CONTROL NO", "CONTROL NO.", "CONTROL #"),
    "client_name": ("CLIENT NAME", "NAME OF CLIENT", "CLIENT'S NAME", "CLIENTS NAME", "CLIENT FULL NAME", "FULL NAME"),
    "party_represented": ("PARTY REPRESENTED", "PARTY ROLE", "APPLICANT ROLE"),
    "sex": ("GENDER / SEX", "GENDER", "SEX"),
    "civil_status": ("CIVIL STATUS", "MARITAL STATUS"),
    "religion": ("RELIGION",),
    "educational_attainment": ("EDUCATIONAL ATTAINMENT", "EDUCATIONAL QUALIFICATION"),
    "citizenship": ("CITIZENSHIP",),
    "language_dialect": ("LANGUAGE / DIALECT", "LANGUAGE", "DIALECT"),
    "title": ("TITLE OF THE CASE", "TITLE", "CASE TITLE"),
    "court": ("COURT / BODY", "COURT", "BODY"),
    "case_no": ("CASE NO.", "CASE NO", "DOCKET NO", "DOCKET NUMBER"),
    "cause_of_action": ("CAUSE OF ACTION",),
    "nature_of_case": ("NATURE OF CASE",),
    "status": ("STATUS OF THE CASE", "CASE STATUS", "STATUS"),
    "last_action": ("LAST ACTION TAKEN", "LAST ACTION"),
    "cause_of_termination": ("CAUSE OF TERMINATION", "TERMINATION CAUSE"),
    "date_of_termination": ("DATE OF TERMINATION", "TERMINATION DATE"),
    "age": ("AGE",),
    "urban": ("URBAN",),
    "rural": ("RURAL",),
    "drugs": ("DRUGS", "DRUG RELATED"),
    "female": ("FEMALE",),
    "senior": ("SENIOR", "SENIOR CITIZEN"),
    "cicl": ("CICL",),
    "date_of_confinement": ("DATE OF CONFINEMENT", "DATE CONFINED"),
    "place_of_detention": ("PLACE OF DETENTION", "DETENTION PLACE"),
    "case_received": ("CASE RECEIVED", "DATE RECEIVED", "DATE OF RECEIPT"),
    "location_type": ("LOCATION TYPE", "INCIDENT LOCATION TYPE"),
    "incident_barangay": ("INCIDENT BARANGAY", "BARANGAY OF INCIDENT", "PLACE OF INCIDENT"),
    "address": ("ADDRESS", "CLIENT ADDRESS"),
    "contact_no": ("CONTACT NUMBER", "CONTACT NO", "CONTACT NO.", "PHONE NUMBER"),
    "relationship": ("RELATIONSHIP TO APPLICANT", "RELATIONSHIP"),
}


def _normalize_header(value: Any) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", str(value or "").upper()).strip()


_HEADER_LOOKUP = {
    _normalize_header(alias): field
    for field, aliases in HEADER_ALIASES.items()
    for alias in aliases
}


def _mapped_header(values: list[Any]) -> dict[str, int]:
    mapped: dict[str, int] = {}
    for index, value in enumerate(values):
        key = _HEADER_LOOKUP.get(_normalize_header(value))
        if key and key not in mapped:
            mapped[key] = index
    return mapped


def _cell_text(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip() or None
    return value


def extract_case_title_client_names(title: Any) -> list[str]:
    """Conservatively extract a defendant list from recognized PP case titles."""
    text = " ".join(str(title or "").split())
    match = re.match(
        r"^(?:PP|PEOPLE(?:\s+OF\s+THE\s+PHILIPPINES)?)\s+(?:VS?\.?|VERSUS)\s+(.+)$",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        return []
    defendant_side = match.group(1).strip().strip(" ,;.")
    if not defendant_side or re.search(r"\b(?:ET\s+AL|ETC)\.?\b", defendant_side, re.IGNORECASE):
        return []
    # These separators are used for the explicit list format; unsupported punctuation
    # and role labels are treated as ambiguous instead of becoming part of a name.
    if any(token in defendant_side for token in (";", "/", "|")):
        return []
    normalized = re.sub(r",\s*and\s+|\s+and\s+|\s*&\s*", "|", defendant_side, flags=re.IGNORECASE)
    names = [part.strip(" ,;.") for part in re.split(r"\s*,\s*|\|", normalized)]
    if not names or any(not name or len(name) > 255 for name in names):
        return []
    if any(re.search(r"\b(?:PLAINTIFF|DEFENDANT|ACCUSED|RESPONDENT)\b", name, re.IGNORECASE) for name in names):
        return []
    return names


def normalize_binary_indicator(value: Any, *, blank_default: str | None = None) -> str | None:
    """Return canonical 1/0 while retaining unexpected input for review."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return blank_default
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)) and value in (0, 1):
        return str(int(value))
    text = str(value).strip().casefold()
    if text in {"1", "1.0", "yes", "true", "y"}:
        return "1"
    if text in {"0", "0.0", "no", "false", "n"}:
        return "0"
    return str(value).strip()


def resolve_incident_location(indicator_rows: list[tuple[Any, Any]]) -> tuple[str | None, bool]:
    """Resolve case location only when every source row has one consistent binary pair."""
    if not indicator_rows:
        return None, False

    resolved: list[str] = []
    incomplete = False
    conflict = False
    for urban_value, rural_value in indicator_rows:
        urban = normalize_binary_indicator(urban_value)
        rural = normalize_binary_indicator(rural_value)
        if urban == "1" and rural == "0":
            resolved.append("Urban")
        elif urban == "0" and rural == "1":
            resolved.append("Rural")
        elif urban == "1" and rural == "1":
            conflict = True
        elif urban in {None, "0"} and rural in {None, "0"}:
            incomplete = True
        else:
            conflict = True

    if len(set(resolved)) > 1:
        conflict = True
    if conflict or incomplete or len(resolved) != len(indicator_rows):
        return None, conflict
    return resolved[0], False


def _rows_to_records(rows: list[list[Any]]) -> tuple[list[dict[str, Any]], int]:
    header_index = -1
    header_map: dict[str, int] = {}
    for index, row in enumerate(rows[:40]):
        candidate = _mapped_header(row)
        if "control_no" in candidate and len(candidate) >= 4:
            header_index, header_map = index, candidate
            break
    if header_index < 0:
        raise ValueError("No recognizable case inventory header row was found.")

    records: list[dict[str, Any]] = []
    processed_rows = 0
    for row_number, row in enumerate(rows[header_index + 1 :], start=header_index + 2):
        if not any(_cell_text(value) is not None for value in row):
            continue
        processed_rows += 1
        values = {
            field: _cell_text(row[column]) if column < len(row) else None
            for field, column in header_map.items()
        }
        for field in ("client_name", "urban", "rural", "drugs", "female", "senior", "cicl"):
            values[f"_{field}_column_present"] = field in header_map
        control = str(values.get("control_no") or "").strip()
        if re.match(r"^TOTAL\s+CASES?\s*:", control, flags=re.IGNORECASE):
            continue
        if control:
            values["control_no"] = control
        values["_row_number"] = row_number
        records.append(values)
    if not records:
        raise ValueError("The workbook contains a header but no case rows.")
    return records, processed_rows


class _ExcelHtmlParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[dict[str, Any]]]] = []
        self.table: list[list[dict[str, Any]]] | None = None
        self.table_stack: list[list[list[dict[str, Any]]]] = []
        self.row: list[dict[str, Any]] | None = None
        self.cell: dict[str, Any] | None = None

    @staticmethod
    def _safe_span(raw: str | None) -> int:
        if not raw:
            return 1
        try:
            value = int(str(raw).strip())
        except (TypeError, ValueError):
            return 1
        return max(1, min(MAX_HTML_SPAN, value))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_map = dict(attrs)
        if tag == "table":
            self.table_stack.append([])
            self.row = None
            self.cell = None
        elif tag == "tr" and self.table_stack:
            if len(self.table_stack[-1]) >= MAX_WORKBOOK_ROWS:
                raise ValueError(_ROW_LIMIT_MESSAGE.format(MAX_WORKBOOK_ROWS))
            self.row = []
        elif tag in {"td", "th"} and self.row is not None:
            if len(self.row) < MAX_WORKBOOK_COLS:
                self.cell = {
                    "text": [],
                    "rowspan": self._safe_span(attrs_map.get("rowspan")),
                    "colspan": self._safe_span(attrs_map.get("colspan")),
                }
            else:
                self.cell = None

    def handle_data(self, data: str) -> None:
        if self.cell is not None:
            self.cell["text"].append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"td", "th"} and self.row is not None and self.cell is not None:
            self.cell["value"] = " ".join("".join(self.cell["text"]).split()) or None
            self.row.append(self.cell)
            self.cell = None
        elif tag == "tr" and self.table_stack and self.row is not None:
            self.table_stack[-1].append(self.row)
            self.row = None
        elif tag == "table" and self.table_stack:
            completed = self.table_stack.pop()
            if completed:
                self.tables.append(completed)
            self.row = None
            self.cell = None


def _expand_html_table(table: list[list[dict[str, Any]]]) -> list[list[Any]]:
    grid: list[list[Any]] = []
    carry_spans: dict[int, tuple[Any, int]] = {}
    total_cells = 0
    for cells in table:
        expanded: list[Any] = []
        column = 0
        pending_spans = carry_spans
        carry_spans = {}

        def fill_spans() -> None:
            nonlocal column
            while column in pending_spans and column < MAX_WORKBOOK_COLS:
                value, remaining = pending_spans.pop(column)
                expanded.append(value)
                if remaining > 1:
                    carry_spans[column] = (value, remaining - 1)
                column += 1

        fill_spans()
        for cell in cells:
            fill_spans()
            if column >= MAX_WORKBOOK_COLS:
                break
            value = cell["value"]
            colspan = min(cell["colspan"], MAX_WORKBOOK_COLS - column)
            rowspan = cell["rowspan"]
            for _ in range(colspan):
                if column >= MAX_WORKBOOK_COLS:
                    break
                if column in pending_spans:
                    fill_spans()
                    if column >= MAX_WORKBOOK_COLS:
                        break
                expanded.append(value)
                if rowspan > 1:
                    carry_spans[column] = (value, rowspan - 1)
                column += 1
        while pending_spans and column < MAX_WORKBOOK_COLS:
            next_column = min(pending_spans)
            if next_column >= MAX_WORKBOOK_COLS:
                break
            while column < next_column and column < MAX_WORKBOOK_COLS:
                expanded.append(None)
                column += 1
            if column in pending_spans:
                fill_spans()
            elif column < MAX_WORKBOOK_COLS:
                expanded.append(None)
                column += 1
        total_cells += len(expanded)
        if total_cells > MAX_HTML_CELLS:
            raise ValueError("HTML workbook exceeds the maximum supported cell limit.")
        grid.append(expanded)
    return grid


def _is_blank_row(values: Iterable[Any]) -> bool:
    return all(value is None or (isinstance(value, str) and not value.strip()) for value in values)


def _header_score(rows: list[list[Any]]) -> int:
    return max((len(_mapped_header(row)) for row in rows[:40]), default=0)


def _zero_padded_contact(value: Any, number_format: str) -> Any:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and float(value).is_integer():
        match = re.fullmatch(r"0+", number_format or "")
        if match:
            return str(int(value)).zfill(len(number_format))
    return value


def _validate_xlsx_archive(content: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise ValueError("The XLSX workbook contains too many archive entries.")
            total_uncompressed = 0
            for info in infos:
                total_uncompressed += max(0, info.file_size)
                if total_uncompressed > MAX_UNCOMPRESSED_XLSX_BYTES:
                    raise ValueError("The XLSX workbook exceeds the uncompressed size limit.")
    except zipfile.BadZipFile as exc:
        raise ValueError("The XLSX workbook is corrupted or unsupported.") from exc


def _decode_html_bytes(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")


def read_workbook(content: bytes, filename: str) -> tuple[list[dict[str, Any]], int, str]:
    if not content:
        raise ValueError("The selected file is empty.")
    if len(content) > MAX_WORKBOOK_BYTES:
        raise ValueError("The file is larger than the 15 MB limit.")
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    if content.startswith(b"PK\x03\x04"):
        _validate_xlsx_archive(content)
        workbook = None
        try:
            from openpyxl import load_workbook

            workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            best_rows: list[list[Any]] = []
            best_filled_rows = 0
            for sheet in workbook.worksheets[:MAX_WORKBOOK_SHEETS]:
                # Blank rows stay as empty entries so source row numbers remain correct.
                raw_rows: list[tuple[Any, ...]] = []
                filled_rows = 0
                previous_row: tuple[Any, ...] | None = None
                blank = True
                for row in sheet.iter_rows(max_col=MAX_WORKBOOK_COLS):
                    # openpyxl repeats one shared tuple for a gap, up to a million times.
                    if row is not previous_row:
                        previous_row = row
                        blank = _is_blank_row(cell.value for cell in row)
                    if blank:
                        raw_rows.append(())
                        continue
                    filled_rows += 1
                    if filled_rows > MAX_WORKBOOK_ROWS:
                        break
                    raw_rows.append(row)
                contact_column = next(
                    (
                        mapped["contact_no"]
                        for row in raw_rows[:40]
                        if (mapped := _mapped_header([cell.value for cell in row])).get("contact_no") is not None
                    ),
                    None,
                )
                candidate = [
                    [
                        _zero_padded_contact(cell.value, cell.number_format)
                        if index == contact_column
                        else cell.value
                        for index, cell in enumerate(row)
                    ]
                    for row in raw_rows
                ]
                if _header_score(candidate) > _header_score(best_rows):
                    best_rows, best_filled_rows = candidate, filled_rows
            if best_filled_rows > MAX_WORKBOOK_ROWS:
                raise ValueError(_ROW_LIMIT_MESSAGE.format(MAX_WORKBOOK_ROWS))
            rows, processed = _rows_to_records(best_rows)
            return rows, processed, "XLSX workbook"
        except ValueError:
            raise
        except ImportError as exc:
            raise ValueError("XLSX reading is unavailable. Install the backend requirements and retry.") from exc
        except Exception as exc:
            raise ValueError("The XLSX workbook is corrupted or unsupported.") from exc
        finally:
            if workbook is not None:
                workbook.close()

    if content.startswith(bytes.fromhex("D0CF11E0A1B11AE1")):
        workbook = None
        try:
            import xlrd

            workbook = xlrd.open_workbook(file_contents=content, on_demand=True)
            best_rows: list[list[Any]] = []
            for sheet in workbook.sheets()[:MAX_WORKBOOK_SHEETS]:
                contact_column = next(
                    (
                        mapped["contact_no"]
                        for row_index in range(min(sheet.nrows, 40))
                        if (mapped := _mapped_header([cell.value for cell in sheet.row(row_index)[:MAX_WORKBOOK_COLS]])).get("contact_no") is not None
                    ),
                    None,
                )
                candidate = []
                for row_index in range(sheet.nrows):
                    values = []
                    row_cells = sheet.row(row_index)[:MAX_WORKBOOK_COLS]
                    for column_index, cell in enumerate(row_cells):
                        if cell.ctype == xlrd.XL_CELL_DATE:
                            try:
                                values.append(xlrd.xldate.xldate_as_datetime(cell.value, workbook.datemode))
                            except (ValueError, OverflowError, xlrd.xldate.XLDateError):
                                values.append(None)
                        elif column_index == contact_column and cell.ctype == xlrd.XL_CELL_NUMBER:
                            try:
                                xf = workbook.xf_list[cell.xf_index]
                                number_format = workbook.format_map[xf.format_key].format_str
                            except (AttributeError, IndexError, KeyError):
                                number_format = ""
                            values.append(_zero_padded_contact(cell.value, number_format))
                        else:
                            values.append(cell.value)
                    candidate.append(values)
                if _header_score(candidate) > _header_score(best_rows):
                    best_rows = candidate
            # The .xls format itself cannot hold more than 65,536 rows a sheet.
            if sum(not _is_blank_row(row) for row in best_rows) > MAX_WORKBOOK_ROWS:
                raise ValueError(_ROW_LIMIT_MESSAGE.format(MAX_WORKBOOK_ROWS))
            rows, processed = _rows_to_records(best_rows)
            return rows, processed, "XLS workbook"
        except ImportError as exc:
            raise ValueError("Legacy XLS reading is unavailable. Install the xlrd dependency and retry.") from exc
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("The legacy XLS workbook is corrupted or unsupported.") from exc
        finally:
            if workbook is not None:
                workbook.release_resources()

    prefix = content[:4096].lstrip(b"\xef\xbb\xbf\x00\t\r\n ").lower()
    if prefix.startswith((b"<!doctype html", b"<html", b"<table")) or b"<table" in prefix[:1000]:
        parser = _ExcelHtmlParser()
        parser.feed(_decode_html_bytes(content))
        candidate_rows = max(
            (_expand_html_table(table) for table in parser.tables),
            key=_header_score,
            default=[],
        )
        rows, processed = _rows_to_records(candidate_rows)
        return rows, processed, "HTML table"

    raise ValueError(f"The file contents are not a supported Excel workbook (.{extension or 'unknown'}).")
