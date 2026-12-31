import io
import importlib.util
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from case_import import is_valid_import_nature_of_case, read_workbook, resolve_incident_location


class CaseImportWorkbookTests(unittest.TestCase):
    def test_nature_of_case_is_only_validated_for_civil_imports(self):
        self.assertTrue(is_valid_import_nature_of_case("Criminal", None))
        self.assertTrue(is_valid_import_nature_of_case("Criminal", "legacy source value"))
        self.assertTrue(is_valid_import_nature_of_case("Civil", "Civil"))
        self.assertFalse(is_valid_import_nature_of_case("Civil", None))
        self.assertFalse(is_valid_import_nature_of_case("Civil", "Unknown"))

    def test_incident_location_maps_unambiguous_indicators(self):
        self.assertEqual(("Urban", False), resolve_incident_location([("1", "0")]))
        self.assertEqual(("Rural", False), resolve_incident_location([("0", "1")]))
        self.assertEqual(("Urban", False), resolve_incident_location([("1", "0"), (1, 0)]))
        self.assertEqual(("Rural", False), resolve_incident_location([(0, 1), ("0", "1")]))

    def test_incident_location_requires_review_for_missing_or_conflicting_indicators(self):
        self.assertEqual((None, False), resolve_incident_location([]))
        self.assertEqual((None, False), resolve_incident_location([(None, None)]))
        self.assertEqual((None, False), resolve_incident_location([("0", "0")]))
        self.assertEqual((None, False), resolve_incident_location([("1", "0"), (None, None)]))
        self.assertEqual((None, True), resolve_incident_location([("1", "1")]))
        self.assertEqual((None, True), resolve_incident_location([("1", "0"), ("0", "1")]))
        self.assertEqual((None, True), resolve_incident_location([("urban?", "0")]))

    def test_html_export_preserves_rowspans_groups_clients_and_skips_total(self):
        html = """<!doctype html><html><body><table>
        <tr><th>CONTROL NUMBER</th><th>CLIENT NAME</th><th>AGE</th><th>ADDRESS</th><th>TITLE OF THE CASE</th><th>STATUS OF THE CASE</th><th>CASE RECEIVED</th><th>LOCATION TYPE</th><th>INCIDENT BARANGAY</th></tr>
        <tr><td rowspan="2">PAO-DEMO-087</td><td>Kennet Lico</td><td>21</td><td>Tibungco</td><td rowspan="2">PP vs. Lico</td><td rowspan="2">Pending</td><td rowspan="2">2026-10-02</td><td rowspan="2">Urban</td><td rowspan="2">Cagangohan</td></tr>
        <tr><td>Christian Misal</td><td>26</td><td>Tubod</td></tr>
        <tr><td>TOTAL CASES: 1</td><td></td><td></td><td></td><td></td><td></td><td></td></tr>
        </table></body></html>"""
        records, processed, source_format = read_workbook(html.encode(), "inventory.xls")
        self.assertEqual("HTML table", source_format)
        self.assertEqual(3, processed)
        self.assertEqual(2, len(records))
        self.assertEqual(["PAO-DEMO-087", "PAO-DEMO-087"], [row["control_no"] for row in records])
        self.assertEqual(["Kennet Lico", "Christian Misal"], [row["client_name"] for row in records])
        self.assertEqual(["21", "26"], [row["age"] for row in records])
        self.assertEqual(["PP vs. Lico", "PP vs. Lico"], [row["title"] for row in records])
        self.assertEqual(["Urban", "Urban"], [row["location_type"] for row in records])
        self.assertEqual(["Cagangohan", "Cagangohan"], [row["incident_barangay"] for row in records])

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "openpyxl is not installed in this environment")
    def test_xlsx_detects_header_below_title_and_keeps_missing_client_name_blank(self):
        from openpyxl import Workbook

        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["PAO Case Inventory"])
        sheet.append(["CONTROL NUMBER", "AGE", "TITLE OF THE CASE", "STATUS OF THE CASE", "CASE RECEIVED"])
        sheet.append(["PAO-DEMO-101", 34, "Sample v. Client", "Pending", "2026-10-02"])
        stream = io.BytesIO()
        workbook.save(stream)
        records, _, source_format = read_workbook(stream.getvalue(), "inventory.xlsx")
        self.assertEqual("XLSX workbook", source_format)
        self.assertEqual(1, len(records))
        self.assertNotIn("client_name", records[0])
        self.assertEqual("PAO-DEMO-101", records[0]["control_no"])

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "openpyxl is not installed in this environment")
    def test_xlsx_preserves_explicit_zero_padded_contact_format(self):
        from openpyxl import Workbook

        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["CONTROL NUMBER", "CLIENT NAME", "AGE", "CONTACT NUMBER"])
        sheet.append(["PAO-DEMO-102", "Sample Client", 30, 9123456789])
        sheet["D2"].number_format = "00000000000"
        stream = io.BytesIO()
        workbook.save(stream)

        records, _, _ = read_workbook(stream.getvalue(), "inventory.xlsx")
        self.assertEqual("09123456789", records[0]["contact_no"])

    def test_unsupported_or_corrupt_file_is_rejected_by_content(self):
        with self.assertRaisesRegex(ValueError, "contents are not a supported"):
            read_workbook(b"not an excel workbook", "records.xlsx")

    @staticmethod
    def _html_inventory(rows):
        body = "".join(f"<tr><td>SYN-{index}</td><td>40</td><td>Sample v. Client</td><td>Pending</td></tr>" for index in range(rows))
        header = "<tr><th>CONTROL NUMBER</th><th>AGE</th><th>TITLE OF THE CASE</th><th>STATUS OF THE CASE</th></tr>"
        return f"<table>{header}{body}</table>".encode()

    def test_html_workbook_over_the_row_limit_is_refused_not_cut_short(self):
        with patch("case_import.MAX_WORKBOOK_ROWS", 50):
            records, _, _ = read_workbook(self._html_inventory(49), "inventory.xls")
            self.assertEqual(49, len(records))
            with self.assertRaisesRegex(ValueError, "50-row limit"):
                read_workbook(self._html_inventory(50), "inventory.xls")

    @staticmethod
    def _xlsx_inventory(rows, change=lambda workbook, sheet: None):
        from openpyxl import Workbook

        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["CONTROL NUMBER", "AGE", "TITLE OF THE CASE", "STATUS OF THE CASE"])
        for index in range(rows):
            sheet.append([f"SYN-{index}", 40, "Sample v. Client", "Pending"])
        change(workbook, sheet)
        stream = io.BytesIO()
        workbook.save(stream)
        return stream.getvalue()

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "openpyxl is not installed in this environment")
    def test_xlsx_row_limit_ignores_blank_rows_and_unrelated_sheets(self):
        from openpyxl.styles import PatternFill

        def stray_space(workbook, sheet):
            sheet.cell(30_000, 1).value = " "

        def coloured_cell(workbook, sheet):
            sheet.cell(30_000, 1).fill = PatternFill("solid", fgColor="FFFF00")

        def long_unrelated_sheet(workbook, sheet):
            notes = workbook.create_sheet("Notes")
            for _ in range(80):
                notes.append(["note"])

        for change in (stray_space, coloured_cell, long_unrelated_sheet):
            with self.subTest(change=change.__name__), patch("case_import.MAX_WORKBOOK_ROWS", 50):
                records, processed, _ = read_workbook(self._xlsx_inventory(10, change), "inventory.xlsx")
                self.assertEqual((10, 10), (len(records), processed))
                self.assertEqual([2, 11], [records[0]["_row_number"], records[-1]["_row_number"]])

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "openpyxl is not installed in this environment")
    def test_xlsx_with_too_many_filled_rows_is_still_refused(self):
        with patch("case_import.MAX_WORKBOOK_ROWS", 50):
            self.assertEqual(49, len(read_workbook(self._xlsx_inventory(49), "inventory.xlsx")[0]))
            with self.assertRaisesRegex(ValueError, "50-row limit"):
                read_workbook(self._xlsx_inventory(50), "inventory.xlsx")

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "openpyxl is not installed in this environment")
    def test_xlsx_gap_keeps_the_source_row_number(self):
        def later_case(workbook, sheet):
            for column, value in enumerate(["SYN-LAST", 41, "Sample v. Client", "Pending"], start=1):
                sheet.cell(200, column).value = value

        with patch("case_import.MAX_WORKBOOK_ROWS", 50):
            records, _, _ = read_workbook(self._xlsx_inventory(3, later_case), "inventory.xlsx")
        self.assertEqual(("SYN-LAST", 200), (records[-1]["control_no"], records[-1]["_row_number"]))

    @unittest.skipUnless(importlib.util.find_spec("xlrd"), "xlrd is not installed in this environment")
    def test_legacy_xls_row_limit_ignores_blank_rows(self):
        import xlrd

        def sheet_with(rows, blank_rows):
            header = ["CONTROL NUMBER", "AGE", "TITLE OF THE CASE", "STATUS OF THE CASE"]
            data = [header] + [[f"SYN-{index}", 40, "Sample v. Client", "Pending"] for index in range(rows)]
            cells = [[SimpleNamespace(value=value, ctype=xlrd.XL_CELL_TEXT) for value in row] for row in data]
            blank = [SimpleNamespace(value="", ctype=xlrd.XL_CELL_EMPTY)] * 4
            cells += [blank] * blank_rows
            return SimpleNamespace(nrows=len(cells), row=cells.__getitem__)

        def read(sheet):
            workbook = SimpleNamespace(sheets=lambda: [sheet], datemode=0, release_resources=lambda: None)
            with patch("xlrd.open_workbook", return_value=workbook), patch("case_import.MAX_WORKBOOK_ROWS", 50):
                return read_workbook(bytes.fromhex("D0CF11E0A1B11AE1"), "inventory.xls")[0]

        self.assertEqual(10, len(read(sheet_with(10, 90))))
        with self.assertRaisesRegex(ValueError, "50-row limit"):
            read(sheet_with(50, 0))


if __name__ == "__main__":
    unittest.main()
