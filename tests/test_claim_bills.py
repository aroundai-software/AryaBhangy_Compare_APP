"""Claim bills stay on the Vouchers sheet and off the job card."""

import unittest
import xml.etree.ElementTree as ET
from datetime import date
from unittest.mock import patch

from compare.engine import CHECK, MATCHED, NO_JOB_CARD, compare
from compare.normalize import (
    is_claim_bill,
    is_left_out_sale,
    service_type_names,
    voucher_types_to_read,
)
from compare.records import Record
from compare.session import merge_tracksheet_for_tally_jcs
from compare.tally_gateway import _record_from_bill, hirise_between


def record(**kwargs):
    values = dict(
        source="tracksheet",
        branch="Aluva",
        on=date(2026, 11, 10),
        financial_year="2026-27",
        job_card="006932",
        vehicle="KL41X6864",
        customer="KUMARAN V P",
        bill="",
        amount="",
        voucher_type="",
        status="Received",
        service="ACCIDENTAL",
        adviser="",
        row_number=1,
    )
    values.update(kwargs)
    return Record(**values)


def claim(**kwargs):
    values = dict(
        source="tally",
        branch="Aluva",
        on=date(2026, 11, 20),
        financial_year="2026-27",
        job_card="",
        vehicle="",
        customer="UNITED INDIA",
        bill="CL100",
        amount="9,000",
        voucher_type="Claim Bill-Labour",
        status="",
        service="Claim Bill-Labour",
        adviser="",
        row_number=1,
        narration="",
        reference="",
        ledgers="UNITED INDIA, LABOUR CHARGES",
        ledamts="9000, 8000",
    )
    values.update(kwargs)
    return Record(**values)


def _voucher(result, number="CL100"):
    found = [row for row in result.vouchers if row.voucher_number == number]
    return found[0] if found else None


class ClaimBillTests(unittest.TestCase):
    def test_names(self):
        self.assertTrue(is_claim_bill("Claim Bill-Labour"))
        self.assertTrue(is_claim_bill("Claim Bill - Parts"))
        self.assertFalse(is_claim_bill("Claim Bill"))
        self.assertFalse(is_claim_bill("SERVICE BILL -GST"))
        self.assertTrue(is_left_out_sale("SALES-TEFLON-GST"))
        self.assertTrue(is_left_out_sale("SALES-ANTI-RUST-COATING-GST"))
        self.assertTrue(is_left_out_sale("SALES-SAPRES-GST"))
        self.assertFalse(is_left_out_sale("SALES-PARTS-GST"))
        self.assertEqual(
            voucher_types_to_read(
                [
                    "Hirise Invoice Service",
                    "SERVICE BILL -GST",
                    "Claim Bill-Labour",
                    "SALES-TEFLON-GST",
                    "SALES-SAPRES-GST",
                ]
            ),
            ["Hirise Invoice Service", "SERVICE BILL -GST", "Claim Bill-Labour"],
        )
        self.assertEqual(
            service_type_names(
                ["Hirise Invoice Service", "SERVICE BILL -GST", "Claim Bill-Parts", "SALES-TEFLON-GST"]
            ),
            ["SERVICE BILL -GST"],
        )

    def test_reference_is_requested_and_sales_types_are_not(self):
        with (
            patch("compare.tally_gateway.ensure_comma_ledgers"),
            patch("compare.tally_gateway.ensure_comma_items"),
            patch("compare.tally_gateway._post", return_value="<BILLS></BILLS>") as post,
        ):
            hirise_between(
                date(2026, 11, 1),
                date(2026, 11, 2),
                voucher_types=[
                    "Hirise Invoice Service",
                    "Claim Bill-Labour",
                    "SALES-ANTI-RUST-COATING-GST",
                ],
            )
        xml = post.call_args.args[0]
        self.assertIn("<SET>$Reference</SET>", xml)
        self.assertIn("Claim Bill-Labour", xml)
        self.assertNotIn("SALES-ANTI-RUST-COATING-GST", xml)

        with patch("compare.tally_gateway._post") as post:
            rows = hirise_between(
                date(2026, 11, 1),
                date(2026, 11, 2),
                voucher_types=["SALES-TEFLON-GST", "SALES-SAPRES-GST"],
            )
        self.assertEqual(rows, [])
        post.assert_not_called()

    def test_a_claim_bill_reads_narration_and_reference_not_the_party(self):
        node = ET.fromstring(
            """<BILL>
            <DATE>20-Nov-2026</DATE>
            <VCHNO>CL100</VCHNO>
            <PARTY>UNITED INDIA - KL99Z9999</PARTY>
            <VCHTYPE>Claim Bill-Labour</VCHTYPE>
            <NARR>body work</NARR>
            <REF>6932/26</REF>
            </BILL>"""
        )
        bill = _record_from_bill(node, 1)
        self.assertEqual(bill.job_card, "006932")
        self.assertEqual(bill.vehicle, "")
        self.assertEqual(bill.narration, "body work")
        self.assertEqual(bill.reference, "6932/26")

        parked = ET.fromstring(
            """<BILL>
            <DATE>20-Nov-2026</DATE>
            <VCHNO>CL101</VCHNO>
            <PARTY>UNITED INDIA - KL99Z9999</PARTY>
            <VCHTYPE>Claim Bill-Parts</VCHTYPE>
            <NARR>KL41X6864</NARR>
            <REF></REF>
            </BILL>"""
        )
        parts = _record_from_bill(parked, 1)
        self.assertEqual(parts.vehicle, "KL41X6864")
        self.assertEqual(parts.job_card, "")

        dealer = ET.fromstring(
            """<BILL>
            <DATE>20-Nov-2026</DATE>
            <VCHNO>CL102</VCHNO>
            <PARTY>UNITED INDIA</PARTY>
            <VCHTYPE>Claim Bill-Labour</VCHTYPE>
            <NARR>JC-KL10BB01-02-2627-002034</NARR>
            <REF></REF>
            </BILL>"""
        )
        coded = _record_from_bill(dealer, 1)
        self.assertEqual(coded.job_card, "002034")
        self.assertEqual(coded.vehicle, "")

    def test_a_hirise_bill_does_not_take_its_job_card_from_the_reference(self):
        node = ET.fromstring(
            """<BILL>
            <DATE>10-Nov-2026</DATE>
            <VCHNO>H1</VCHNO>
            <PARTY>KUMARAN - KL41X6864</PARTY>
            <VCHTYPE>Hirise Invoice Service</VCHTYPE>
            <NARR></NARR>
            <REF>6932/26</REF>
            </BILL>"""
        )
        bill = _record_from_bill(node, 1)
        self.assertEqual(bill.job_card, "")
        self.assertEqual(bill.vehicle, "KL41X6864")
        self.assertEqual(bill.reference, "6932/26")

    def test_job_card_in_the_narration_matches_that_card_only(self):
        cards = [
            record(job_card="006932", vehicle="KL41X6864"),
            record(job_card="007000", vehicle="KL07AW0728", row_number=2),
        ]
        bill = claim(narration="KL07AW0728", reference="6932/26")
        result = compare(cards, [bill])
        self.assertEqual(result.outcomes, [])
        row = _voucher(result)
        self.assertEqual(row.status, MATCHED)
        self.assertEqual(row.job_card, "006932")
        self.assertEqual(row.job_card_row, "006932")
        self.assertEqual(row.registration, "KL07AW0728")
        self.assertIn("reference", row.note)

    def test_job_card_in_the_reference_matches_when_the_narration_has_none(self):
        bill = claim(narration="insurer approved", reference="6932/26")
        result = compare([record()], [bill])
        row = _voucher(result)
        self.assertEqual(row.status, MATCHED)
        self.assertEqual(row.job_card, "006932")
        self.assertEqual(row.job_card_row, "006932")
        self.assertEqual(row.registration, "")
        self.assertIn("reference", row.note)

    def test_a_job_card_that_is_not_on_the_tracksheet_stays_no_job_card(self):
        bill = claim(narration="Jobcard No : JC-KL100001-02-2627-006999, KL41X6864")
        result = compare([record(job_card="006932")], [bill])
        row = _voucher(result)
        self.assertEqual(row.status, NO_JOB_CARD)
        self.assertEqual(row.job_card_row, "")
        self.assertIn("006999", row.note)
        self.assertIn("narration", row.note)
        self.assertEqual(result.outcomes, [])

    def test_vehicle_only_matches_the_one_card_in_this_compare(self):
        bill = claim(narration="", reference="parked KL41X6864")
        result = compare([record()], [bill])
        row = _voucher(result)
        self.assertEqual(row.status, MATCHED)
        self.assertEqual(row.job_card, "")
        self.assertEqual(row.job_card_row, "006932")
        self.assertEqual(row.registration, "KL41X6864")

    def test_vehicle_on_two_cards_is_not_chosen_by_date(self):
        cards = [
            record(job_card="006100", on=date(2026, 11, 1)),
            record(job_card="006400", on=date(2026, 11, 15), row_number=2),
        ]
        bill = claim(narration="KL41X6864", on=date(2026, 11, 16))
        result = compare(cards, [bill])
        row = _voucher(result)
        self.assertEqual(row.status, CHECK)
        self.assertEqual(row.job_card_row, "")
        self.assertIn("more than one job card", row.note)
        self.assertEqual(result.outcomes, [])

    def test_one_job_card_on_two_vehicles_is_not_chosen(self):
        cards = [
            record(vehicle="KL41X6864"),
            record(vehicle="KL07AW0728", row_number=2),
        ]
        bill = claim(narration="6932/26")
        result = compare(cards, [bill])
        row = _voucher(result)
        self.assertEqual(row.status, CHECK)
        self.assertEqual(row.job_card_row, "")

    def test_the_same_card_entered_twice_still_matches(self):
        cards = [record(row_number=1), record(row_number=2)]
        result = compare(cards, [claim(narration="6932/26")])
        row = _voucher(result)
        self.assertEqual(row.status, MATCHED)
        self.assertEqual(row.job_card_row, "006932")

    def test_the_same_number_in_two_years_is_not_chosen(self):
        cards = [
            record(financial_year="2025-26"),
            record(financial_year="2026-27", row_number=2),
        ]
        result = compare(cards, [claim(reference="6932/26")])
        row = _voucher(result)
        self.assertEqual(row.status, CHECK)
        self.assertEqual(row.job_card_row, "")

    def test_another_branch_stays_no_job_card(self):
        result = compare(
            [record(branch="Angamaly")],
            [claim(narration="Jobcard No : JC-KL100001-02-2627-006932")],
        )
        row = _voucher(result)
        self.assertEqual(row.status, NO_JOB_CARD)
        self.assertEqual(row.job_card_row, "")

    def test_a_party_vehicle_is_ignored(self):
        bill = claim(vehicle="KL41X6864", narration="approved by the insurer", reference="")
        result = compare([record()], [bill])
        row = _voucher(result)
        self.assertEqual(row.status, NO_JOB_CARD)
        self.assertEqual(row.registration, "")
        self.assertIn("No vehicle or job card number", row.note)

    def test_a_card_outside_the_date_window_still_matches_by_job_card(self):
        old = record(on=date(2026, 8, 1))
        result = compare([old], [claim(narration="6932/26", on=date(2026, 11, 20))])
        row = _voucher(result)
        self.assertEqual(row.status, MATCHED)
        self.assertEqual(row.job_card_row, "006932")

    def test_an_outside_card_is_fetched_from_the_job_card_on_the_claim(self):
        old = record(on=date(2026, 8, 1))
        bill = claim(narration="6932/26", job_card="006932")

        def fetch(numbers):
            self.assertEqual(numbers, ["006932"])
            return [old]

        merged = merge_tracksheet_for_tally_jcs([], [bill], "Aluva", fetch)
        result = compare(merged, [bill])
        row = _voucher(result)
        self.assertEqual(row.status, MATCHED)
        self.assertEqual(row.job_card_row, "006932")

    def test_claim_money_is_not_added_to_the_job_card(self):
        card = record(job_card="006552", on=date(2026, 11, 10))
        hirise = record(
            source="tally",
            job_card="006552",
            vehicle="KL41X6864",
            on=date(2026, 11, 12),
            bill="H100",
            amount="500",
            voucher_type="Hirise Invoice Service",
            ledgers="KUMARAN - KL41X6864, LABOUR CHARGES",
            ledamts="500, 500",
        )
        service = record(
            source="tally",
            job_card="006552",
            vehicle="KL41X6864",
            on=date(2026, 11, 14),
            bill="HO/SS1671/26-27",
            amount="140",
            voucher_type="SERVICE BILL -GST",
            ledgers="KUMARAN - KL41X6864, LABOUR CHARGES",
            ledamts="140, 140",
        )
        insurer = claim(
            narration="Jobcard No : JC-KL100001-02-2627-006552, KL41X6864",
            bill="CL900",
            on=date(2026, 11, 20),
        )
        result = compare([card], [hirise, service, insurer])
        self.assertEqual(len(result.outcomes), 1)
        outcome = result.outcomes[0]
        self.assertEqual(outcome.job_card, "006552")
        self.assertEqual(outcome.labour, "640")
        self.assertEqual(outcome.amount, "640")
        self.assertNotIn("CL900", outcome.tally_bills)
        self.assertNotIn("CL900", outcome.reason)
        row = _voucher(result, "CL900")
        self.assertEqual(row.status, MATCHED)
        self.assertEqual(row.job_card_row, "006552")
        self.assertEqual(row.total, "9,000")
        self.assertEqual(row.labour, "8,000")

    def test_claim_bill_parts_shows_spares_not_labour(self):
        bill = claim(
            bill="HO/CP/148/26-27",
            voucher_type="Claim Bill-Parts",
            service="Claim Bill-Parts",
            amount="12,253",
            customer="UNIVERSAL SOMPO GENERAL INSURANCE COMPANY LIMITED",
            ledgers=(
                "UNIVERSAL SOMPO GENERAL INSURANCE COMPANY LIMITED, "
                "GST-SALES-PARTS, Output-SGST 9%, Output-CGST 9%"
            ),
            ledamts="12253, 10383.87, 934.565, 934.565",
            narration="KL41X6864",
        )
        card = record(vehicle="KL41X6864")
        result = compare([card], [bill])
        row = _voucher(result, "HO/CP/148/26-27")
        self.assertEqual(row.spares, "10,383.87")
        self.assertEqual(row.labour, "")
        self.assertEqual(row.total, "12,253")
        self.assertNotIn("GST-SALES-PARTS", row.ledgers or "")

    def test_a_zero_claim_bill_stays_on_the_voucher_sheet(self):
        result = compare([], [claim(amount="0", ledgers="", ledamts="", narration="")])
        self.assertEqual(result.outcomes, [])
        row = _voucher(result)
        self.assertEqual(row.status, NO_JOB_CARD)
        self.assertNotIn("Zero bill", row.note)

    def test_the_three_sales_types_are_left_out(self):
        card = record()
        bills = [
            claim(
                voucher_type=name,
                service=name,
                bill=name,
                narration="6932/26",
                vehicle="KL41X6864",
                job_card="006932",
            )
            for name in (
                "SALES-TEFLON-GST",
                "SALES-ANTI-RUST-COATING-GST",
                "SALES-SAPRES-GST",
            )
        ]
        result = compare([card], bills, service_types=bills and [bill.voucher_type for bill in bills])
        self.assertEqual(result.vouchers, [])
        self.assertEqual(result.outcomes, [])

    def test_a_parts_sale_that_was_ticked_is_still_read(self):
        bill = record(
            source="tally",
            job_card="",
            vehicle="",
            on=date(2026, 11, 10),
            bill="P1",
            amount="794",
            voucher_type="SALES-PARTS-GST",
            customer="Phone Pay",
        )
        result = compare([], [bill], service_types=["SALES-PARTS-GST"])
        self.assertEqual(len(result.vouchers), 1)
        self.assertEqual(result.vouchers[0].voucher_type, "SALES-PARTS-GST")


if __name__ == "__main__":
    unittest.main()
