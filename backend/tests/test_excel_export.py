"""Tests for writing assigned officials back into the source workbook."""

from io import BytesIO

from openpyxl import Workbook, load_workbook

from services.excel_export import EXPECTED_HEADERS, fill_assignment_workbook
from test_support import IsolatedDatabaseTestCase


class ExcelExportTests(IsolatedDatabaseTestCase):
    def source_workbook(self, correct_headers=True):
        workbook = Workbook()
        sheet = workbook.active
        for column, expected in EXPECTED_HEADERS.items():
            sheet.cell(
                row=8,
                column=column,
                value=expected if correct_headers else f"Hibás {expected}",
            )
        output = BytesIO()
        workbook.save(output)
        return output.getvalue()

    def test_export_writes_referee_and_assistants_to_mapped_columns(self):
        match = {
            "excel_row": 9,
            "referee": {"id": "R1", "name": "Játékvezető"},
            "assistant": [
                {"id": "R2", "name": "Asszisztens 1"},
                {"id": "R3", "name": "Asszisztens 2"},
            ],
        }
        output = fill_assignment_workbook(self.source_workbook(), [match])
        sheet = load_workbook(output).active
        self.assertEqual(sheet.cell(9, 20).value, "R1")
        self.assertEqual(sheet.cell(9, 21).value, "Játékvezető")
        self.assertEqual(sheet.cell(9, 24).value, "R2")
        self.assertEqual(sheet.cell(9, 25).value, "Asszisztens 1")
        self.assertEqual(sheet.cell(9, 26).value, "R3")
        self.assertEqual(sheet.cell(9, 27).value, "Asszisztens 2")

    def test_export_clears_existing_officials_for_unassigned_match(self):
        workbook_bytes = self.source_workbook()
        workbook = load_workbook(BytesIO(workbook_bytes))
        sheet = workbook.active
        for column in EXPECTED_HEADERS:
            sheet.cell(9, column, "Régi adat")
        modified = BytesIO()
        workbook.save(modified)

        output = fill_assignment_workbook(
            modified.getvalue(), [{"excel_row": 9, "referee": None, "assistant": []}]
        )
        exported_sheet = load_workbook(output).active
        self.assertTrue(all(exported_sheet.cell(9, column).value is None for column in EXPECTED_HEADERS))

    def test_export_rejects_unexpected_assignment_headers(self):
        with self.assertRaisesRegex(ValueError, "oszlopai"):
            fill_assignment_workbook(self.source_workbook(correct_headers=False), [])

    def test_export_rejects_missing_original_excel_row(self):
        with self.assertRaisesRegex(ValueError, "eredeti Excel-sora"):
            fill_assignment_workbook(self.source_workbook(), [{"excel_row": 2}])
