import unittest
from datetime import date

from compare.engine import ADDED, CHECK, KEEP, compare
from compare.records import Record
from compare.session import branch_guard


def card(**kwargs):
    values = dict(
        source="tracksheet",
        branch="Aluva",
        on=date(2026, 11, 10),
        financial_year="2026-27",
        job_card="006100",
        vehicle="KL41X1234",
        customer="RAVI",
        bill="",
        amount="",
        voucher_type="",
        status="Received",
        service="PAID",
        adviser="",
        row_number=1,
    )
    values.update(kwargs)
    return Record(**values)


def bill(**kwargs):
    values = dict(
        source="tally",
        branch="Aluva",
        on=date(2026, 11, 10),
        financial_year="2026-27",
        job_card="006100",
        vehicle="KL41X1234",
        customer="RAVI",
        bill="KL10000126007000",
        amount="1000",
        voucher_type="Hirise Invoice Service",
        status="",
        service="",
        adviser="",
        row_number=1,
        labour="500",
        spares="300",
    )
    values.update(kwargs)
    return Record(**values)


class BranchGuardTests(unittest.TestCase):
    branches = ["Aluva", "Bigwing Aluva", "Bigwing Angamaly", "Angamaly"]

    def test_the_same_branch_continues(self):
        message, found = branch_guard(
            "Aluva", "Arya Bhangy Motors, Aluva - (2025-2026)", self.branches
        )
        self.assertEqual(message, "")
        self.assertEqual(found, "Aluva")

    def test_bigwing_open_and_aluva_selected_stops(self):
        message, found = branch_guard(
            "Aluva", "Arya Bhangy Motors, Bigwing Aluva - (2025-2026)", self.branches
        )
        self.assertIn("Bigwing Aluva", message)
        self.assertIn("Aluva", message)
        self.assertEqual(found, "")

    def test_aluva_open_and_bigwing_selected_stops(self):
        message, found = branch_guard(
            "Bigwing Aluva", "Arya Bhangy Motors, Aluva - (2025-2026)", self.branches
        )
        self.assertIn("choose the correct company or branch", message)
        self.assertEqual(found, "")

    def test_all_branches_uses_the_company_branch(self):
        message, found = branch_guard(
            "All branches", "Arya Bhangy Motors, Aluva - (2025-2026)", self.branches
        )
        self.assertEqual(message, "")
        self.assertEqual(found, "Aluva")

    def test_angamally_company_is_the_angamaly_branch(self):
        company = "Arya Bhangy Motors,Angamally Branch - (2025-2026)"
        message, found = branch_guard("Angamaly", company, self.branches)
        self.assertEqual(message, "")
        self.assertEqual(found, "Angamaly")
        message, found = branch_guard("Aluva", company, self.branches)
        self.assertIn("Tally : Angamaly", message)
        self.assertIn("App : Aluva", message)
        self.assertEqual(found, "")

    def test_bigwing_angamally_keeps_the_longer_branch(self):
        company = "Arya Bhangy Motors, Bigwing Angamally - (2025-2026)"
        message, found = branch_guard("Bigwing Angamaly", company, self.branches)
        self.assertEqual(message, "")
        self.assertEqual(found, "Bigwing Angamaly")
        message, found = branch_guard("Angamaly", company, self.branches)
        self.assertIn("Tally : Bigwing Angamaly", message)
        self.assertEqual(found, "")

    def test_a_company_with_no_branch_stops(self):
        message, found = branch_guard("Aluva", "Some Other Company", self.branches)
        self.assertIn("Some Other Company", message)
        self.assertIn("choose the correct company or branch", message)
        self.assertEqual(found, "")


class MatchRuleTests(unittest.TestCase):
    def test_a_card_45_days_before_the_bill_joins(self):
        result = compare(
            [card(on=date(2026, 9, 26))],
            [bill(on=date(2026, 11, 10))],
        )
        self.assertEqual(result.count(ADDED), 1)

    def test_a_card_46_days_before_the_bill_is_left_out(self):
        result = compare(
            [card(on=date(2026, 9, 25))],
            [bill(on=date(2026, 11, 10))],
        )
        self.assertEqual(result.count(CHECK), 1)
        self.assertIn("not on the Tracksheet", result.outcomes[0].reason)
        self.assertEqual(result.outcomes[0].suggest_job_card, "")

    def test_a_card_7_days_after_the_bill_joins_and_8_days_does_not(self):
        inside = compare(
            [card(on=date(2026, 11, 17))],
            [bill(on=date(2026, 11, 10))],
        )
        outside = compare(
            [card(on=date(2026, 11, 18))],
            [bill(on=date(2026, 11, 10))],
        )
        self.assertEqual(inside.count(ADDED), 1)
        self.assertIn("not on the Tracksheet", outside.outcomes[0].reason)

    def test_same_vehicle_and_same_date_keeps_the_tracksheet_jc(self):
        result = compare(
            [card(job_card="002846", vehicle="KL63L4643", on=date(2026, 11, 10))],
            [bill(job_card="003144", vehicle="KL63L4643", on=date(2026, 11, 10), bill="KL10000126003144")],
        )
        row = result.outcomes[0]
        self.assertEqual(row.job_card, "002846")
        self.assertEqual(row.mark, ADDED)
        self.assertIn("003144", row.reason)
        self.assertEqual(result.vouchers[0].job_card, "003144")
        self.assertEqual(result.vouchers[0].job_card_row, "002846")

    def test_a_one_character_vehicle_difference_is_ready_for_write_all(self):
        result = compare(
            [card(job_card="006279", vehicle="KL07AW0728", on=date(2026, 10, 12))],
            [bill(job_card="006279", vehicle="KL04AW0728", on=date(2026, 10, 12))],
        )
        row = result.outcomes[0]
        self.assertEqual(row.mark, CHECK)
        self.assertTrue(row.allow_bulk_write)
        self.assertIn("KL07AW0728 / KL04AW0728", row.vehicle)
        self.assertIn("ready to write", row.reason)

    def test_a_larger_vehicle_difference_is_not_in_write_all(self):
        result = compare(
            [card(job_card="006279", vehicle="KL07AW0728", on=date(2026, 10, 12))],
            [bill(job_card="006279", vehicle="KL99ZZ9999", on=date(2026, 10, 12))],
        )
        row = result.outcomes[0]
        self.assertEqual(row.mark, CHECK)
        self.assertFalse(row.allow_bulk_write)
        self.assertIn("nothing was written", row.reason.lower())

    def test_rule_3_and_rule_4_together_write_neither_card(self):
        result = compare(
            [
                card(job_card="002846", vehicle="KL63L4643", on=date(2026, 11, 10)),
                card(job_card="003144", vehicle="KL63L4644", on=date(2026, 11, 10), row_number=2),
            ],
            [bill(job_card="003144", vehicle="KL63L4643", on=date(2026, 11, 10))],
        )
        self.assertEqual(result.count(ADDED), 0)
        self.assertFalse(any(row.allow_bulk_write for row in result.outcomes))
        self.assertTrue(any("more than one" in row.reason for row in result.outcomes))

    def test_a_blank_registration_joins_on_job_card_and_branch(self):
        result = compare(
            [card(job_card="004869", vehicle="", customer="SOMEONE ELSE", on=date(2026, 9, 2))],
            [bill(job_card="004869", vehicle="KL40T9852", customer="RADHAKRISHNAN", on=date(2026, 9, 4))],
        )
        row = result.outcomes[0]
        self.assertEqual(row.mark, ADDED)
        self.assertEqual(row.job_card, "004869")
        self.assertIn("branch", row.reason)

    def test_each_bill_stays_on_the_job_card_printed_on_it(self):
        result = compare(
            [
                card(job_card="006100", on=date(2026, 11, 1)),
                card(job_card="006400", on=date(2026, 11, 5), row_number=2),
            ],
            [
                bill(job_card="006100", on=date(2026, 11, 12), bill="KL10000126006001"),
                bill(job_card="006400", on=date(2026, 11, 6), bill="KL10000126006002", row_number=2),
            ],
        )
        by_card = {row.job_card: row for row in result.outcomes}
        self.assertEqual(by_card["006100"].tally_bills, "KL10000126006001")
        self.assertEqual(by_card["006400"].tally_bills, "KL10000126006002")

    def test_two_visits_without_job_cards_pair_in_date_order(self):
        result = compare(
            [
                card(job_card="006100", on=date(2026, 11, 1)),
                card(job_card="006400", on=date(2026, 11, 15), row_number=2),
            ],
            [
                bill(job_card="", on=date(2026, 11, 2), bill="KL10000126006001"),
                bill(job_card="", on=date(2026, 11, 16), bill="KL10000126006002", row_number=2),
            ],
        )
        by_card = {row.job_card: row for row in result.outcomes if row.job_card}
        self.assertEqual(by_card["006100"].tally_bills, "KL10000126006001")
        self.assertEqual(by_card["006400"].tally_bills, "KL10000126006002")
        self.assertTrue(all(row.mark == ADDED for row in by_card.values()))

    def test_the_same_job_card_entered_twice_is_not_written(self):
        result = compare(
            [
                card(job_card="002100", vehicle="KL63K7411", on=date(2026, 11, 2)),
                card(job_card="002100", vehicle="KL63K7411", on=date(2026, 11, 4), row_number=2),
            ],
            [bill(job_card="002100", vehicle="KL63K7411", on=date(2026, 11, 5))],
        )
        self.assertEqual(result.count(CHECK), 1)
        self.assertEqual(result.count(ADDED), 0)
        self.assertIn("more than once", result.outcomes[0].reason)
        self.assertFalse(result.outcomes[0].allow_bulk_write)

    def test_a_service_bill_9_days_later_joins_and_11_days_does_not(self):
        track = [card(job_card="006552", on=date(2026, 11, 1), vehicle="KL36D9085")]
        hirise = bill(
            job_card="006552",
            vehicle="KL36D9085",
            on=date(2026, 11, 1),
            bill="KL10000126006552",
        )
        near = bill(
            job_card="",
            vehicle="KL36D9085",
            on=date(2026, 11, 10),
            bill="HO/SS1671",
            voucher_type="SERVICE BILL -GST",
            labour="1000",
            row_number=2,
        )
        far = bill(
            job_card="",
            vehicle="KL36D9085",
            on=date(2026, 11, 12),
            bill="HO/SS1672",
            voucher_type="SERVICE BILL -GST",
            labour="1000",
            row_number=3,
        )
        joined = compare(track, [hirise, near])
        service = next(row for row in joined.vouchers if row.voucher_number == "HO/SS1671")
        self.assertEqual(service.status, "Matched")
        self.assertEqual(service.job_card_row, "006552")
        left = compare(track, [hirise, far])
        self.assertTrue(any("could not be joined" in row.reason for row in left.outcomes))

    def test_a_service_bill_inside_two_jobs_is_added_to_neither(self):
        result = compare(
            [
                card(job_card="006100", on=date(2026, 11, 1)),
                card(job_card="006400", on=date(2026, 11, 8), row_number=2),
            ],
            [
                bill(job_card="006100", on=date(2026, 11, 2), bill="KL10000126006001"),
                bill(job_card="006400", on=date(2026, 11, 9), bill="KL10000126006002", row_number=2),
                bill(
                    job_card="",
                    on=date(2026, 11, 10),
                    bill="HO/AMC",
                    voucher_type="SERVICE BILL -GST",
                    labour="1000",
                    row_number=3,
                ),
            ],
        )
        self.assertTrue(any("another job" in row.reason or "left out" in row.reason for row in result.outcomes))
        self.assertEqual(result.count(ADDED), 0)
        self.assertFalse(any(row.allow_bulk_write for row in result.outcomes))

    def test_a_service_bill_with_a_job_card_joins_that_card(self):
        result = compare(
            [card(job_card="006552", on=date(2026, 11, 1), vehicle="KL36D9085")],
            [
                bill(job_card="006552", vehicle="KL36D9085", on=date(2026, 11, 1), bill="KL10000126006552"),
                bill(
                    job_card="006552",
                    vehicle="KL36D9085",
                    on=date(2026, 11, 20),
                    bill="HO/SS1800",
                    voucher_type="SERVICE BILL -GST",
                    labour="1000",
                    row_number=2,
                ),
            ],
        )
        self.assertFalse(any("could not be joined" in row.reason for row in result.outcomes))
        self.assertTrue(any(row.mark in (ADDED, KEEP) for row in result.outcomes))
