import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "z_trackdemo"))

import server  # noqa: E402


class DemoVoucherTests(unittest.TestCase):
    def setUp(self):
        # ignore_cleanup_errors: Windows can keep the sqlite file locked briefly.
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        server.DB_PATH = Path(self._tmp.name) / "trackdemo.db"
        server.init_db()

    def test_upsert_is_idempotent_by_number_and_branch(self):
        first = {
            "Voucher Number": "V1",
            "Branch": "Aluva",
            "Date": "2026-11-01",
            "Voucher Type": "Claim Bill-Labour",
            "Party": "INS",
            "Labour": 100,
            "Spares": None,
            "Total": 118,
            "Status": "Matched",
            "Ledger Lines": "LABOUR CHARGES | 100",
        }
        con = server.connect()
        try:
            summary = server.upsert_vouchers(con, [first])
            con.commit()
            self.assertEqual(summary["updated"], 1)

            first["Labour"] = 200
            first["Total"] = 236
            summary = server.upsert_vouchers(con, [first])
            rows = con.execute("SELECT * FROM tally_vouchers").fetchall()
            con.commit()
        finally:
            con.close()
        self.assertEqual(summary["updated"], 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["labour"], 200)
        self.assertEqual(rows[0]["voucher_number"], "V1")
        self.assertEqual(rows[0]["branch"], "Aluva")

    def test_list_vouchers_returns_rows(self):
        con = server.connect()
        try:
            server.upsert_vouchers(
                con,
                [
                    {
                        "Voucher Number": "A1",
                        "Branch": "Kalady",
                        "Status": "No job card",
                        "Party": "Walk-in",
                    }
                ],
            )
            con.commit()
        finally:
            con.close()
        listed = server.list_vouchers()
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["vouchers"][0]["voucher_number"], "A1")
        self.assertEqual(listed["vouchers"][0]["status"], "No job card")

    def test_invalid_branch_is_rejected(self):
        con = server.connect()
        try:
            summary = server.upsert_vouchers(
                con,
                [{"Voucher Number": "X", "Branch": "Nowhere"}],
            )
            con.commit()
        finally:
            con.close()
        self.assertEqual(summary["updated"], 0)
        self.assertFalse(summary["results"][0]["ok"])


if __name__ == "__main__":
    unittest.main()
