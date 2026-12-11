"""A Tally bill that does not add up stays on Check manually."""

import unittest
from datetime import date

from compare.engine import ADDED, CHECK, KEEP, _fill_amount_gap, _hold_for_amount_gap, compare
from compare.records import Outcome, Record


def record(**kwargs):
    values = dict(
        source="tracksheet",
        branch="Aluva",
        on=date(2026, 11, 18),
        financial_year="2026-27",
        job_card="007551",
        vehicle="KL21Y8658",
        customer="JAMES BARNABAS BRUNO",
        bill="6668",
        amount="822.14",
        voucher_type="",
        status="Received",
        service="Repair Job",
        adviser="Joshy",
        row_number=1,
        labour="200",
        spares="496.73",
    )
    values.update(kwargs)
    return Record(**values)


LEDGERS = "JAMES - KL21Y8658, LABOUR CHARGES, SERVICE-GST, Output CGST, Output SGST"
BALANCED = "822.14, 200, 496.73, 62.70, 62.71"


class AmountGapTests(unittest.TestCase):
    def test_a_bill_that_adds_up_is_not_held(self):
        bill = record(
            source="tally",
            voucher_type="Hirise Invoice Service",
            ledgers=LEDGERS,
            ledamts=BALANCED,
        )
        result = compare([record()], [bill])
        self.assertEqual(result.outcomes[0].mark, KEEP)
        self.assertNotIn("totals differ", result.outcomes[0].reason)

    def test_the_original_card_with_gst_inside_labour_is_not_held(self):
        """007551 on the original site stores 236 and 586, which already include GST."""
        card = record(labour="236", spares="586", amount="822")
        bill = record(
            source="tally",
            voucher_type="Hirise Invoice Service",
            ledgers=LEDGERS,
            ledamts=BALANCED,
            labour="200",
            spares="496.73",
            amount="822.14",
        )
        result = compare([card], [bill])
        self.assertEqual(result.outcomes[0].mark, ADDED)
        self.assertNotIn("totals differ", result.outcomes[0].reason)
        self.assertEqual(result.outcomes[0].labour, "200")
        self.assertEqual(result.outcomes[0].spares, "496.73")

    def test_a_gap_over_five_rupees_stays_on_check_manually(self):
        bill = record(
            source="tally",
            voucher_type="Hirise Invoice Service",
            ledgers=LEDGERS,
            ledamts="1,058.14, 200, 496.73, 62.70, 62.71",
            amount="1,058.14",
        )
        result = compare([record()], [bill])
        row = result.outcomes[0]
        self.assertEqual(row.mark, CHECK)
        self.assertIn("totals differ", row.reason)
        self.assertIn("236", row.reason)
        self.assertFalse(row.allow_bulk_write)

    def test_five_rupees_is_left_and_five_rupees_and_one_paisa_is_held(self):
        balanced = {
            "labour": 200.0,
            "spares": 496.73,
            "gst": 125.41,
            "total": 822.14,
            "ledger_total": 822.14,
            "unreadable": False,
        }
        self.assertEqual(_fill_amount_gap(balanced), 0)
        five = dict(balanced, total=827.14, ledger_total=827.14)
        self.assertEqual(_fill_amount_gap(five), 5)
        over = dict(balanced, total=827.15, ledger_total=827.15)
        self.assertEqual(_fill_amount_gap(over), 5.01)
        held = _hold_for_amount_gap(Outcome(mark=KEEP, reason="match"), over)
        self.assertEqual(held.mark, CHECK)
        left = _hold_for_amount_gap(Outcome(mark=KEEP, reason="match"), five)
        self.assertEqual(left.mark, KEEP)

    def test_a_one_character_vehicle_is_not_in_write_all_when_the_bill_does_not_add_up(self):
        ready = Outcome(
            mark=CHECK,
            allow_bulk_write=True,
            reason=(
                "Job Card 007551 is on the Tracksheet for KL21Y8658. "
                "The Tally bill is for KL21Y8659. "
                "The vehicle numbers do not match. "
                "Bill #, Labour, Spares, Total, and VAS are ready to write. "
                "The Tracksheet vehicle stays."
            ),
        )
        fill = {
            "labour": 200.0,
            "spares": 496.73,
            "gst": 125.41,
            "total": 1058.14,
            "ledger_total": 1058.14,
            "unreadable": False,
        }
        held = _hold_for_amount_gap(ready, fill)
        self.assertEqual(held.mark, CHECK)
        self.assertFalse(held.allow_bulk_write)
        self.assertNotIn("ready to write", held.reason)
        self.assertIn("totals differ", held.reason)
        self.assertIn("vehicle numbers do not match", held.reason)

    def test_an_unreadable_ledger_list_is_not_an_amount_gap(self):
        self.assertIsNone(_fill_amount_gap({"unreadable": True, "total": 100, "labour": 1}))


if __name__ == "__main__":
    unittest.main()
