"""Tests for supported workbook parsing and import validation."""

from datetime import date, time
from io import BytesIO

from openpyxl import Workbook

from services.excel_import import import_matches_from_excel
from test_support import IsolatedDatabaseTestCase


HEADERS = [
    "Versenytípus",
    "Megye Név",
    "Dátum",
    "Időpont",
    "Mérkőzés státusza",
    "Verseny név",
    "Hazai csapat",
    "Vendég csapat",
    "Cím",
    "Korosztály",
]


class ExcelImportTests(IsolatedDatabaseTestCase):
    def make_row(self, **overrides):
        row = {
            "Versenytípus": "Területi I.",
            "Megye Név": "Hajdú-Bihar",
            "Dátum": date(2040, 6, 1),
            "Időpont": time(10, 30),
            "Mérkőzés státusza": "Tervezett",
            "Verseny név": "Vármegyei U-14 A",
            "Hazai csapat": "Teszt FC",
            "Vendég csapat": "Próba SE",
            "Cím": "Debrecen",
            "Korosztály": "U-14",
        }
        row.update(overrides)
        return row

    def make_workbook(self, rows, headers=None):
        workbook = Workbook()
        sheet = workbook.active
        for column, header in enumerate(headers or HEADERS, start=1):
            sheet.cell(row=8, column=column, value=header)
        for row_number, row in enumerate(rows, start=9):
            for column, header in enumerate(headers or HEADERS, start=1):
                sheet.cell(row=row_number, column=column, value=row.get(header))
        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        return output

    def test_import_normalizes_match_fields_and_source_row(self):
        matches, warnings = import_matches_from_excel(
            self.make_workbook([self.make_row()])
        )
        self.assertEqual(warnings, [])
        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match["excel_row"], 9)
        self.assertEqual(match["date"], "2040-06-01")
        self.assertEqual(match["time"], "10:30")
        self.assertEqual(match["location"], "Debrecen")
        self.assertEqual(match["required_referees"], 2)
        self.assertEqual(match["required_cadre"], "Megye 1")

    def test_import_rejects_missing_required_column(self):
        headers = [header for header in HEADERS if header != "Hazai csapat"]
        with self.assertRaisesRegex(ValueError, "Hiányzó oszlop.*Hazai csapat"):
            import_matches_from_excel(self.make_workbook([], headers=headers))

    def test_import_rejects_missing_required_cell(self):
        with self.assertRaisesRegex(ValueError, "Hazai csapat.*Excel sor 9"):
            import_matches_from_excel(
                self.make_workbook([self.make_row(**{"Hazai csapat": " "})])
            )

    def test_deleted_and_u6_to_u11_rows_are_skipped(self):
        rows = [
            self.make_row(**{"Mérkőzés státusza": "Törölt"}),
            self.make_row(**{"Korosztály": "U-11"}),
            self.make_row(**{"Hazai csapat": "Megmaradó FC"}),
        ]
        matches, _ = import_matches_from_excel(self.make_workbook(rows))
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["excel_row"], 11)
        self.assertEqual(matches[0]["id"], 1)
        self.assertEqual(matches[0]["home_team"], "Megmaradó FC")

    def test_missing_address_uses_debrecen_and_returns_warning(self):
        matches, warnings = import_matches_from_excel(
            self.make_workbook([self.make_row(**{"Cím": None})])
        )
        self.assertEqual(matches[0]["location"], "Debrecen")
        self.assertTrue(any("üres a Cím mező" in warning for warning in warnings))

    def test_unknown_hajdu_bihar_town_falls_back_to_debrecen(self):
        matches, warnings = import_matches_from_excel(
            self.make_workbook([self.make_row(**{"Cím": "Próbatelep"})])
        )
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["location"], "Debrecen")
        self.assertTrue(any("Debrecennel számolunk" in warning for warning in warnings))

    def test_unknown_town_outside_hajdu_bihar_is_excluded(self):
        matches, warnings = import_matches_from_excel(
            self.make_workbook([self.make_row(**{
                "Megye Név": "Borsod-Abaúj-Zemplén",
                "Cím": "Ismeretlen település",
            })])
        )
        self.assertEqual(matches, [])
        self.assertTrue(any("kihagytuk" in warning for warning in warnings))
