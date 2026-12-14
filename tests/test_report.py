import tempfile
import unittest
from pathlib import Path

from compare.engine import ADDED
from compare.records import Outcome, VoucherRow
from compare.report import JOB_HEADERS, VOUCHER_HEADERS, _voucher_cells, write_report


class ReportTests(unittest.TestCase):
    def test_excel_has_job_cards_and_vouchers_sheets(self):
        self.assertEqual(
            JOB_HEADERS,
            [
                "Action Status",
                "JC Number",
                "Date",
                "Registration",
                "Customer Name",
                "Service Type",
                "Adviser",
                "Technician",
                "Tracksheet VAS",
                "Tally VAS",
                "Items",
                "Bill Number",
                "Labour (before GST)",
                "Spares (before GST)",
                "Total (with GST)",
                "Reason",
            ],
        )
        self.assertNotIn("VAS Canvassed", JOB_HEADERS)
        self.assertIn("Voucher Number", VOUCHER_HEADERS)
        self.assertIn("Customer name", VOUCHER_HEADERS)
        self.assertEqual(
            VOUCHER_HEADERS.index("Customer name"),
            VOUCHER_HEADERS.index("Ledger Lines") - 1,
        )
        outcomes = [
            Outcome(
                mark=ADDED,
                reason="Add VAS",
                job_card="007194",
                vehicle="KL41W6899",
                track_bill="6400",
                vas="Chain Lube, Teflon, Anti-Rust",
                sheet_vas="Chain Lube, Teflon",
                tally_vas="Chain Lube, Anti-Rust",
                items="ENGINE OIL 1",
                labour="259",
                spares="1,293",
            )
        ]
        vouchers = [
            VoucherRow(
                voucher_number="KL10000126006400",
                when="10 Nov 2026",
                registration="KL41W6899",
                job_card="007194",
                labour="259.60",
                spares="1,293.83",
                vas="CHAIN LUBRICATION (VAS)",
                items="ENGINE OIL 1",
                has_job_card=True,
                customer="YADHU - KL 24U 3793",
                ledgers="AMC(SERVICE)",
            )
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out.xlsx"
            notes = []

            def progress(label, done=None, total=None):
                notes.append((label, done, total))

            write_report(
                str(path),
                ["Aryabhangy Tracksheet compare"],
                outcomes,
                vouchers,
                progress=progress,
            )
            from openpyxl import load_workbook

            book = load_workbook(path)
            self.assertEqual(
                book.sheetnames,
                [
                    "Job Cards",
                    "Vouchers",
                    "Added to track",
                    "Removed from tracksheet",
                    "Check manually",
                    "No change",
                ],
            )
            self.assertNotIn("Summary", book.sheetnames)
            self.assertEqual([c.value for c in book["Job Cards"][1]], JOB_HEADERS)
            item_column = JOB_HEADERS.index("Items") + 1
            self.assertEqual(book["Job Cards"].cell(2, item_column).value, "ENGINE OIL 1")
            self.assertEqual(
                book["Job Cards"].cell(2, JOB_HEADERS.index("Tracksheet VAS") + 1).value,
                "Chain Lube, Teflon",
            )
            self.assertEqual(
                book["Job Cards"].cell(2, JOB_HEADERS.index("Tally VAS") + 1).value,
                "Chain Lube, Anti-Rust",
            )
            self.assertEqual([c.value for c in book["Vouchers"][1]], VOUCHER_HEADERS)
            self.assertNotIn("Has Job Card", VOUCHER_HEADERS)
            self.assertEqual(book["Vouchers"]["A2"].value, "KL10000126006400")
            customer_column = VOUCHER_HEADERS.index("Customer name") + 1
            ledger_column = VOUCHER_HEADERS.index("Ledger Lines") + 1
            self.assertEqual(
                book["Vouchers"].cell(2, customer_column).value,
                "YADHU - KL 24U 3793",
            )
            self.assertEqual(book["Vouchers"].cell(2, ledger_column).value, "AMC(SERVICE)")
            item_column = VOUCHER_HEADERS.index("Item Lines") + 1
            self.assertEqual(book["Vouchers"].cell(2, item_column).value, "ENGINE OIL 1")

            # Old saved compares: full ledger list, no customer field.
            old = VoucherRow(
                voucher_number="HO/1",
                ledgers="YADHU - KL 24U 3793, AMC(SERVICE), CGST, SGST, ROUNDOFF",
            )
            cells = _voucher_cells(old)
            self.assertEqual(cells[customer_column - 1], "YADHU - KL 24U 3793")
            self.assertEqual(cells[ledger_column - 1], "AMC(SERVICE)")
            self.assertNotIn("CGST", cells[ledger_column - 1])
            # Sales ledger SERVICE-GST is display noise, not a bill line.
            sales = VoucherRow(
                voucher_number="HO/2",
                ledgers=(
                    "ARUN - KL 07DK 6784, SERVICE-GST, LABOUR CHARGE, "
                    "Output-SGST 9%, Output-CGST 9%"
                ),
            )
            sales_cells = _voucher_cells(sales)
            self.assertEqual(sales_cells[customer_column - 1], "ARUN - KL 07DK 6784")
            self.assertEqual(sales_cells[ledger_column - 1], "LABOUR CHARGE")
            self.assertNotIn("SERVICE-GST", sales_cells[ledger_column - 1])
            self.assertTrue(any(label == "Job Cards" for label, _d, _t in notes))
            self.assertTrue(any(label == "Saving file" for label, _d, _t in notes))
            jobs = book["Job Cards"]
            self.assertEqual(jobs["A2"].alignment.vertical, "top")
            self.assertGreaterEqual(jobs.column_dimensions["B"].width, 8)
            self.assertLessEqual(jobs.column_dimensions["K"].width, 48)
            # Short rows stay compact; long Items/Reason can grow but stay capped.
            self.assertLessEqual(jobs.row_dimensions[2].height or 15, 90)

    def test_column_widths_follow_content(self):
        from compare.report import fit_column_widths, row_height_for

        widths = fit_column_widths(
            ["A", "Items", "Reason"],
            [["x", "SHORT", "ok"], ["y", "ENGINE OIL\nFILTER", "a" * 80]],
            [20, 48, 55],
        )
        self.assertGreaterEqual(widths[1], 10)
        self.assertLessEqual(widths[1], 48)
        self.assertEqual(widths[2], 55)
        self.assertEqual(row_height_for(["a", "one\ntwo\nthree", "r"], {1}), 18 + 13 * 2)


if __name__ == "__main__":
    unittest.main()
