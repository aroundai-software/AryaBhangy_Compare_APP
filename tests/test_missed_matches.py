import unittest
from datetime import date

from compare.engine import ADDED, CHECK, compare
from compare.normalize import (
    financial_year_from_order,
    vehicle_in_narration,
    vehicle_key,
)
from compare.records import Record
from compare.session import merge_tracksheet_for_tally_jcs
from compare.tally_gateway import _vouchers_from_xml


def record(**kwargs):
    values = dict(
        source="tracksheet",
        branch="Angamaly",
        on=date(2026, 10, 1),
        financial_year="2026-27",
        job_card="002034",
        vehicle="KL63L6721",
        customer="JOSE",
        bill="",
        amount="",
        voucher_type="",
        status="Received",
        service="PAID",
        adviser="Delsy Anil",
        row_number=2,
    )
    values.update(kwargs)
    return Record(**values)


def tally(**kwargs):
    values = dict(source="tally", bill="KL10BB0126001976", amount="1,180", voucher_type="Hirise Invoice Service")
    values.update(kwargs)
    return record(**values)


class OrderNumberTests(unittest.TestCase):
    def test_dealer_code_in_the_order_number_is_not_a_vehicle(self):
        narration = "Jobcard No : JC-KL10BB01-02-2627-002034, Jobcard Date : 1-Oct-26"
        self.assertEqual(vehicle_in_narration(narration), "")

    def test_a_vehicle_written_in_the_narration_is_still_read(self):
        narration = "Jobcard No : JC-KL10BB01-02-2627-002034, Reg KL 63 L 6721"
        self.assertEqual(vehicle_in_narration(narration), "KL63L6721")

    def test_job_card_year_comes_from_the_order_number(self):
        self.assertEqual(financial_year_from_order("JC-KL10BB01-02-2526-001900"), "2025-26")
        self.assertEqual(financial_year_from_order("Jobcard No : JC-KL100001-02-2627-007050"), "2026-27")
        self.assertEqual(financial_year_from_order("007322/26"), "")

    def test_party_number_without_a_letter_is_the_vehicle(self):
        text = """<BILLS><BILL>
          <DATE>1-Oct-26</DATE>
          <VCHNO>KL10BB0126001976</VCHNO>
          <PARTY>BINOY KURIAN KL639257</PARTY>
          <NARR>Jobcard No : JC-KL10BB01-02-2627-002034, Jobcard Date : 1-Oct-26</NARR>
        </BILL></BILLS>"""
        records = _vouchers_from_xml(text)
        self.assertEqual(records[0].job_card, "002034")
        self.assertEqual(records[0].vehicle, "KL639257")
        self.assertEqual(records[0].financial_year, "2026-27")


class PaddedVehicleTests(unittest.TestCase):
    def test_last_part_is_padded_to_four_digits(self):
        self.assertEqual(vehicle_key("KL63G80"), "KL63G0080")
        self.assertEqual(vehicle_key("KL42579"), "KL42579")
        self.assertNotEqual(vehicle_key("KL42579"), vehicle_key("KL420579"))
        self.assertEqual(vehicle_key("KL07BW685"), "KL07BW0685")
        self.assertEqual(vehicle_key("KL63K3944"), "KL63K3944")

    def test_padded_and_short_numbers_match_and_the_sheet_spelling_is_kept(self):
        result = compare(
            [record(vehicle="KL63G80")],
            [tally(vehicle="KL63G0080")],
        )
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.count(CHECK), 0)
        self.assertEqual(result.outcomes[0].vehicle, "KL63G80")

    def test_padding_alone_does_not_fetch_the_job_card_again(self):
        asked = []
        merge_tracksheet_for_tally_jcs(
            [record(vehicle="KL63G80")],
            [tally(vehicle="KL63G0080")],
            "Angamaly",
            lambda numbers: asked.extend(numbers) or [],
        )
        self.assertEqual(asked, [])


class NearMatchTests(unittest.TestCase):
    def test_one_character_off_is_a_suggestion_and_stays_in_check_manually(self):
        bill = tally(
            job_card="002503",
            vehicle="KL63L7962",
            customer="PAUL VARGHESE",
            on=date(2026, 10, 23),
        )
        card = record(
            job_card="002421",
            vehicle="KL63L7965",
            customer="SELVARAJ",
            on=date(2026, 10, 16),
            sheet_row_id=42,
        )
        result = compare([card], [bill])
        self.assertEqual(result.count(ADDED), 0)
        self.assertEqual(result.count(CHECK), 1)
        outcome = result.outcomes[0]
        self.assertEqual(outcome.suggest_job_card, "")
        self.assertNotIn("Possible match", outcome.reason)
        self.assertIn("not on the Tracksheet", outcome.reason)

    def test_one_character_off_with_the_same_customer_is_a_suggestion(self):
        bill = tally(
            job_card="002503",
            vehicle="KL63L7962",
            customer="PAUL VARGHESE KL63L7962",
            on=date(2026, 10, 23),
        )
        card = record(
            job_card="002421",
            vehicle="KL63L7965",
            customer="PAUL VARGHESE",
            on=date(2026, 10, 16),
            sheet_row_id=42,
        )
        result = compare([card], [bill])
        outcome = result.outcomes[0]
        self.assertEqual(outcome.suggest_job_card, "002421")
        self.assertEqual(outcome.suggest_vehicle, "KL63L7965")
        self.assertEqual(outcome.sheet_row_id, 42)
        self.assertIn("Possible match: JC 002421, KL63L7965, one character off", outcome.reason)

    def test_a_different_customer_blocks_a_last_4_suggestion(self):
        bill = tally(
            job_card="006853",
            vehicle="KL41R2932",
            customer="INCHEON MOTORS PRIVATE LIMITED",
            on=date(2026, 10, 29),
        )
        card = record(
            job_card="006886",
            vehicle="KL07R2932",
            customer="SELVARAJ",
            on=date(2026, 10, 30),
        )
        result = compare([card], [bill])
        self.assertEqual(result.outcomes[0].suggest_job_card, "")

    def test_narration_customer_can_unlock_a_possible_match(self):
        bill = tally(
            job_card="005663",
            vehicle="KL41N8406",
            customer="THE NATIONAL COUNCIL OF YMCASOFINDIA",
            narration=(
                "Jobcard.No :JC-KL100001-02-2627-005663, "
                "Jobcard.Date :23-Sep-26, Vehicle Model :ACTIVA, "
                "Customer Name :YMCA ALUVA PROJECT"
            ),
            on=date(2026, 9, 23),
        )
        card = record(
            job_card="005473",
            vehicle="KL41N8406",
            customer="YMCA ALUVA PROJECT",
            on=date(2026, 9, 18),
            sheet_row_id=5,
        )
        result = compare([card], [bill])
        outcome = result.outcomes[0]
        self.assertEqual(outcome.mark, CHECK)
        self.assertEqual(outcome.suggest_job_card, "005473")
        self.assertEqual(outcome.suggest_vehicle, "KL41N8406")
        self.assertIn("Possible match: JC 005473, KL41N8406, same vehicle, 5 days apart.", outcome.reason)
        self.assertNotIn("customer names differ", outcome.reason)

    def test_same_vehicle_last_resort_when_names_differ(self):
        bill = tally(
            job_card="006853",
            vehicle="KL41R2932",
            customer="INCHEON MOTORS PRIVATE LIMITED",
            on=date(2026, 10, 29),
        )
        card = record(
            job_card="006886",
            vehicle="KL41R2932",
            customer="DIRECTOR",
            on=date(2026, 10, 30),
            sheet_row_id=9,
        )
        result = compare([card], [bill])
        outcome = result.outcomes[0]
        self.assertEqual(outcome.mark, CHECK)
        self.assertEqual(outcome.suggest_job_card, "006886")
        self.assertIn("Possible match: JC 006886, KL41R2932, same vehicle, 1 day apart.", outcome.reason)
        self.assertIn("The customer names differ.", outcome.reason)

    def test_same_last_4_digits_within_45_days_is_a_suggestion(self):
        bill = tally(job_card="006853", vehicle="KL41R2932", on=date(2026, 10, 29))
        card = record(job_card="006886", vehicle="KL07R2932", on=date(2026, 10, 30))
        result = compare([card], [bill])
        self.assertIn("same last 4 digits, 1 day apart", result.outcomes[0].reason)
        self.assertEqual(result.outcomes[0].suggest_job_card, "006886")

    def test_same_last_4_digits_46_days_apart_is_not_suggested(self):
        bill = tally(job_card="006853", vehicle="KL41R2932", on=date(2026, 10, 29))
        card = record(job_card="006886", vehicle="KL07R2932", on=date(2026, 9, 13))
        result = compare([card], [bill])
        self.assertEqual(result.outcomes[0].suggest_job_card, "")
        self.assertNotIn("Possible match", result.outcomes[0].reason)

    def test_a_card_from_before_the_range_is_only_a_suggestion(self):
        bill = tally(
            job_card="006853",
            vehicle="KL41R2932",
            customer="INCHEON MOTORS PRIVATE LIMITED",
            on=date(2026, 10, 29),
        )
        earlier = record(
            job_card="006886",
            vehicle="KL41R2932",
            customer="INCHEON MOTORS PRIVATE LIMITED and DIRECTOR",
            on=date(2026, 9, 20),
            sheet_row_id=7,
        )
        result = compare([], [bill], suggestion_records=[earlier])
        self.assertEqual(len(result.outcomes), 1)
        self.assertEqual(result.outcomes[0].mark, CHECK)
        self.assertEqual(result.outcomes[0].suggest_job_card, "006886")
        self.assertEqual(result.outcomes[0].sheet_row_id, 7)
        self.assertIn("same vehicle, 39 days apart", result.outcomes[0].reason)

    def test_an_exact_match_is_not_turned_into_a_suggestion(self):
        result = compare([record()], [tally()])
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.outcomes[0].suggest_job_card, "")


class BillDateWindowTests(unittest.TestCase):
    def test_a_june_card_and_a_november_card_are_both_kept(self):
        june = record(on=date(2026, 6, 1), job_card="002100", vehicle="KL63K7411")
        november = record(
            on=date(2026, 11, 2),
            job_card="002100",
            vehicle="KL63K7411",
            row_number=3,
        )
        bill = tally(on=date(2026, 11, 5), job_card="002100", vehicle="KL63K7411")
        result = compare([june, november], [bill])
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.count(CHECK), 0)
        self.assertEqual(result.outcomes[0].job_card, "002100")
        self.assertNotIn("more than once", result.outcomes[0].reason)

    def test_a_card_months_before_the_bill_still_matches(self):
        june = record(on=date(2026, 6, 1), job_card="002100", vehicle="KL63K7411")
        bill = tally(on=date(2026, 11, 5), job_card="002100", vehicle="KL63K7411")
        result = compare([june], [bill])
        self.assertEqual(result.count(ADDED), 0)
        self.assertEqual(result.count(CHECK), 1)
        self.assertIn("not on the Tracksheet", result.outcomes[0].reason)
        self.assertEqual(result.outcomes[0].suggest_job_card, "")

    def test_two_cards_near_the_bill_stay_a_duplicate(self):
        first = record(on=date(2026, 11, 2), job_card="002100", vehicle="KL63K7411")
        second = record(
            on=date(2026, 11, 4),
            job_card="002100",
            vehicle="KL63K7411",
            row_number=3,
        )
        bill = tally(on=date(2026, 11, 5), job_card="002100", vehicle="KL63K7411")
        result = compare([first, second], [bill])
        self.assertEqual(result.count(ADDED), 0)
        self.assertEqual(result.count(CHECK), 1)
        self.assertIn("more than once", result.outcomes[0].reason)

    def test_cards_months_apart_with_no_bill_are_separate(self):
        june = record(on=date(2026, 6, 1), job_card="002100", vehicle="KL63K7411")
        november = record(
            on=date(2026, 11, 2),
            job_card="002100",
            vehicle="KL63K7411",
            row_number=3,
        )
        result = compare([june, november], [])
        self.assertEqual(result.count(CHECK), 0)
        self.assertEqual(result.uncovered_rows, 2)

    def test_a_card_45_days_before_the_bill_still_matches(self):
        card = record(on=date(2026, 9, 21), job_card="002100", vehicle="KL63K7411")
        bill = tally(on=date(2026, 11, 5), job_card="002100", vehicle="KL63K7411")
        result = compare([card], [bill])
        self.assertEqual(result.count(ADDED), 1)

    def test_a_card_46_days_before_the_bill_is_left_out(self):
        card = record(on=date(2026, 9, 20), job_card="002100", vehicle="KL63K7411")
        bill = tally(on=date(2026, 11, 5), job_card="002100", vehicle="KL63K7411")
        result = compare([card], [bill])
        self.assertEqual(result.count(ADDED), 0)
        self.assertEqual(result.count(CHECK), 1)
        self.assertIn("not on the Tracksheet", result.outcomes[0].reason)
        self.assertEqual(result.outcomes[0].suggest_job_card, "")


class JobCardAndBranchTests(unittest.TestCase):
    def test_bill_with_no_vehicle_pairs_with_the_only_card_for_that_job_card(self):
        result = compare([record()], [tally(vehicle="")])
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.count(CHECK), 0)
        self.assertEqual(result.outcomes[0].vehicle, "KL63L6721")

    def test_card_opened_in_march_and_billed_in_april_pairs(self):
        track = [record(on=date(2026, 3, 30), financial_year="2025-26")]
        bills = [tally(on=date(2026, 4, 2), financial_year="2026-27")]
        result = compare(track, bills)
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.count(CHECK), 0)

    def test_same_job_card_with_another_vehicle_stays_in_check_manually(self):
        track = [record(on=date(2026, 3, 30), financial_year="2025-26")]
        bills = [tally(on=date(2026, 4, 2), financial_year="2026-27", vehicle="KL41J5596")]
        result = compare(track, bills)
        self.assertEqual(result.count(ADDED), 0)
        self.assertEqual(result.count(CHECK), 1)
        self.assertIn("vehicle numbers do not match", result.outcomes[0].reason)

    def test_job_card_in_two_years_on_the_sheet_keeps_the_bill_year(self):
        track = [
            record(on=date(2025, 6, 1), financial_year="2025-26", vehicle="KL41J5596"),
            record(on=date(2026, 10, 1), financial_year="2026-27"),
        ]
        bills = [tally(on=date(2026, 10, 2), financial_year="2026-27")]
        result = compare(track, bills)
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.outcomes[0].vehicle, "KL63L6721")


if __name__ == "__main__":
    unittest.main()
