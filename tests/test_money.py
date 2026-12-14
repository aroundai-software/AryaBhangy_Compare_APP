import unittest

from compare.money import (
    classify_voucher,
    decide_vas,
    ledger_fill_parts,
    merge_kept_vas,
    money_matches,
    split_amount_list,
    set_comma_items,
    split_item_list,
    set_comma_ledgers,
    split_name_list,
    tally_bill_total,
    totals_match,
    track_bill_total,
    vas_extra,
    vas_missing,
    apply_claim_parts_bucket,
    voucher_customer_and_ledgers,
)
from compare.records import Record
from datetime import date


class MoneyTests(unittest.TestCase):
    def test_labour_spares_from_gst_ledgers(self):
        items = "ENGINE OIL 1, CONSUMABLES CON-01"
        ledgers = (
            "SANEESH - KL 41W 6899, SERVICE-GST, CHAIN LUBRICATION (VAS), "
            "Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, Output-CGST 9%-Labour, Adjust A/C"
        )
        ledamts = "1553.43, 1096.47, 220.00, 98.67, 98.67, 19.80, 19.80, 0.02"
        classified = classify_voucher(items, ledgers, ledamts)
        self.assertEqual(classified["spares"], "1,293.81")
        self.assertEqual(classified["labour"], "259.60")
        self.assertTrue(money_matches("259.60", classified["labour"]))
        self.assertTrue(money_matches("1,293.81", classified["spares"]))
        self.assertIn("CHAIN LUBE", classified["vas"].upper())

    def test_stock_name_with_internal_comma_stays_one_item(self):
        raw = (
            "ENGINE OIL MB 600ML\n"
            "CONSUMABLES CON-01\n"
            "RUBBER, MOUNT 90543MV9670\n"
            "WASHER,12MM DRAIN 9410912000\n"
            "BULB, TAIL LIGHT 34906GBG750"
        )
        names = split_item_list(raw)
        self.assertEqual(len(names), 5)
        self.assertEqual(names[2], "RUBBER, MOUNT 90543MV9670")
        self.assertEqual(names[3], "WASHER,12MM DRAIN 9410912000")
        self.assertEqual(names[4], "BULB, TAIL LIGHT 34906GBG750")

        # Tagged Tally FullList keeps commas inside names.
        tagged = (
            "ENGINE OIL MB 600ML##AB##, "
            "RUBBER, MOUNT 90543MV9670##AB##, "
            "WASHER,12MM DRAIN 9410912000##AB##"
        )
        self.assertEqual(
            split_item_list(tagged),
            [
                "ENGINE OIL MB 600ML",
                "RUBBER, MOUNT 90543MV9670",
                "WASHER,12MM DRAIN 9410912000",
            ],
        )

        # Legacy untagged FullList / older History: split on comma+space,
        # but keep comma-inside names like RUBBER, MOUNT.
        legacy = (
            "ENGINE OIL MB 600ML, CONSUMABLES CON-01, O RING DS-5058, "
            "RUBBER, MOUNT 90543MV9670, WASHER, 12MM DRAIN 9410912000, "
            "BULB, TAIL LIGHT 34906GBG750, NUT, SPECIAL, 28MM 90202KPL900"
        )
        legacy_names = split_item_list(legacy)
        self.assertEqual(
            legacy_names,
            [
                "ENGINE OIL MB 600ML",
                "CONSUMABLES CON-01",
                "O RING DS-5058",
                "RUBBER, MOUNT 90543MV9670",
                "WASHER, 12MM DRAIN 9410912000",
                "BULB, TAIL LIGHT 34906GBG750",
                "NUT, SPECIAL, 28MM 90202KPL900",
            ],
        )

        pipe_name = "RINGSET,PISTON O|S.13031-KRM-305"
        self.assertEqual(split_item_list(pipe_name), [pipe_name])
        self.assertEqual(
            split_item_list(f"ENGINE OIL\n{pipe_name}\nWASHER,12MM DRAIN"),
            ["ENGINE OIL", pipe_name, "WASHER,12MM DRAIN"],
        )

        classified = classify_voucher(raw, "SERVICE-GST", "100")
        self.assertIn("RUBBER, MOUNT 90543MV9670", classified["items"])
        self.assertEqual(len(split_item_list(classified["items"])), 5)

    def test_stock_items_join_only_when_the_name_is_one_stock_item(self):
        set_comma_items(
            [
                "SW UNIT, HORN  35180-KWP-901",
                "RUBBER,  MOUNT 90543MV9670",
                "WASHER, 12MM DRAIN 9410912000",
                "BULB, TAIL LIGHT 34906GBG750",
                "NUT, SPECIAL, 28MM 90202KPL900",
                "BELT,DRIVE 23100K0LDK1",
                "BALL, STEEL, #5",
                "BALL, STEEL, #8",
            ]
        )
        try:
            bill = (
                "SCOOTER OIL, CONSUMABLES CON-01, O RING DS-5058, "
                "GASKET HEAD COV, AIR FILTER, BELT, "
                "SPARK PLUG MR7C-9N(31917-KWP-D01), "
                "SW UNIT, HORN  35180-KWP-901, WASHER,12MM DRAIN"
            )
            self.assertEqual(
                split_item_list(bill),
                [
                    "SCOOTER OIL",
                    "CONSUMABLES CON-01",
                    "O RING DS-5058",
                    "GASKET HEAD COV",
                    "AIR FILTER",
                    "BELT",
                    "SPARK PLUG MR7C-9N(31917-KWP-D01)",
                    "SW UNIT, HORN 35180-KWP-901",
                    "WASHER,12MM DRAIN",
                ],
            )
            self.assertEqual(
                split_item_list("BALL, STEEL, #5, SCOOTER OIL"),
                ["BALL, STEEL, #5", "SCOOTER OIL"],
            )
            self.assertEqual(
                split_item_list("BALL, STEEL, WIDGET"),
                ["BALL", "STEEL", "WIDGET"],
            )
        finally:
            set_comma_items(None)

    def test_money_exact_match_no_rupee_slack(self):
        self.assertTrue(money_matches("259.60", "259.60"))
        self.assertTrue(money_matches("1,293.83", "1293.83"))
        self.assertFalse(money_matches("259", "259.60"))
        self.assertFalse(money_matches("1293", "1,293.83"))
        self.assertFalse(money_matches("259", "262"))

    def test_vas_add_and_extra(self):
        self.assertEqual(vas_missing("Chain Lube", "CHAIN LUBRICATION (VAS), RSA"), ["RSA"])
        self.assertEqual(vas_extra("Chain Lube, RSA", "CHAIN LUBRICATION (VAS)"), ["RSA"])

    def test_voucher_customer_and_ledgers_for_excel(self):
        customer, ledgers = voucher_customer_and_ledgers(
            "YADHU - KL 24U 3793, AMC(SERVICE), CGST, SGST, ROUNDOFF"
        )
        self.assertEqual(customer, "YADHU - KL 24U 3793")
        self.assertEqual(ledgers, "AMC(SERVICE)")
        customer, ledgers = voucher_customer_and_ledgers(
            "SHAJI SUNDAR-KL 41V 9153, TEFLON COATING (VAS), Output-CGST 9%, "
            "Output-SGST 9%, Adjust A/C"
        )
        self.assertEqual(customer, "SHAJI SUNDAR-KL 41V 9153")
        self.assertEqual(ledgers, "TEFLON COATING (VAS)")
        customer, ledgers = voucher_customer_and_ledgers(
            "ARUN - KL 07DK 6784, SERVICE-GST, LABOUR CHARGE, "
            "Output-SGST 9%, Output-CGST 9%"
        )
        self.assertEqual(customer, "ARUN - KL 07DK 6784")
        self.assertEqual(ledgers, "LABOUR CHARGE")
        self.assertNotIn("SERVICE-GST", ledgers)
        customer, ledgers = voucher_customer_and_ledgers(
            "UNIVERSAL SOMPO, GST-SALES-PARTS, Output-SGST 9%, Output-CGST 9%"
        )
        self.assertNotIn("GST-SALES-PARTS", ledgers)

    def test_gst_sales_parts_is_spares_not_labour(self):
        parts = ledger_fill_parts(
            "UNIVERSAL SOMPO, GST-SALES-PARTS, Output-SGST 9%, Output-CGST 9%",
            "12253, 10383.87, 934.565, 934.565",
            party_name="UNIVERSAL SOMPO",
        )
        self.assertEqual(parts["spares"], 10383.87)
        self.assertEqual(parts["labour"], 0.0)
        self.assertEqual(parts["total"], 12253)

    def test_claim_parts_bucket_moves_unknown_charge_to_spares(self):
        parts = {
            "labour": 5000.0,
            "spares": 0.0,
            "total": 5900.0,
            "gst": 900.0,
            "vas": [],
            "vas_amounts": {},
            "unknown": [],
            "unreadable": False,
        }
        moved = apply_claim_parts_bucket(parts, "INSURER, PARTS CHARGE, CGST, SGST")
        self.assertEqual(moved["spares"], 5000.0)
        self.assertEqual(moved["labour"], 0.0)
        kept = apply_claim_parts_bucket(parts, "INSURER, LABOUR CHARGES, CGST, SGST")
        self.assertEqual(kept["labour"], 5000.0)
        self.assertEqual(kept["spares"], 0.0)

    def test_vas_from_ledgers_only_not_stock_items(self):
        """Spare names with VAS-like words must stay in ITEMS, not VAS."""
        items = (
            "ENGINE OIL MB 600ML\n"
            "INJECTOR ASSY,FUEL 16450K0PD60\n"
            "WASHER,12MM DRAIN 9410912000"
        )
        ledgers = (
            "PARTY - KL 08BV 2237, Paid Service, SERVICE-GST, "
            "Output-SGST 9%-Labour, Output-CGST 9%-Labour"
        )
        ledamts = "2000, 500, 1000, 45, 45"
        classified = classify_voucher(items, ledgers, ledamts)
        self.assertEqual(classified["vas"], "")
        self.assertIn("INJECTOR ASSY,FUEL 16450K0PD60", classified["items"])
        self.assertNotIn("INJECTOR ASSY", classified["vas"])

    def test_bill_totals_allow_small_rounding(self):
        self.assertTrue(totals_match(1412, 1413.48))
        self.assertFalse(totals_match(1412, 1500))

    def test_track_and_tally_bill_total_helpers(self):
        track = Record(
            source="tracksheet",
            branch="Aluva",
            on=date(2026, 11, 12),
            financial_year="2026-27",
            job_card="007357",
            vehicle="KL32Q5712",
            customer="Arun",
            bill="6484",
            amount="",
            voucher_type="",
            status="Delivered",
            service="Repair",
            adviser="",
            row_number=1,
            labour="914",
            spares="498",
        )
        tally = Record(
            source="tally",
            branch="Aluva",
            on=date(2026, 11, 12),
            financial_year="2026-27",
            job_card="007357",
            vehicle="KL32Q5712",
            customer="Arun",
            bill="KL10000126006484",
            amount="1,413.48",
            voucher_type="Hirise Invoice Service",
            status="",
            service="",
            adviser="",
            row_number=1,
            labour="914.50",
            spares="498.99",
        )
        self.assertEqual(track_bill_total(track), 1412.0)
        self.assertEqual(tally_bill_total([tally]), 1413.48)
        self.assertTrue(totals_match(track_bill_total(track), tally_bill_total([tally])))

    def test_written_card_uses_the_with_tax_bill_amount(self):
        written = Record(
            source="tracksheet",
            branch="Aluva",
            on=date(2026, 9, 24),
            financial_year="2026-27",
            job_card="005721",
            vehicle="KL41W4558",
            customer="Customer",
            bill="5241",
            amount="2,360.82",
            voucher_type="",
            status="Received",
            service="PAID",
            adviser="",
            row_number=1,
            labour="600",
            spares="1,400.70",
        )
        self.assertEqual(track_bill_total(written), 2360.82)
        self.assertTrue(totals_match(track_bill_total(written), 2360.82))

    def test_small_bill_keeps_the_with_tax_total(self):
        """GST under ₹2 must not be dropped (spares 7.63, bill total 9)."""
        small = Record(
            source="tracksheet",
            branch="Aluva",
            on=date(2026, 10, 27),
            financial_year="2026-27",
            job_card="006753",
            vehicle="KL11BY5399",
            customer="Customer",
            bill="5979",
            amount="9",
            voucher_type="",
            status="Received",
            service="Paid",
            adviser="",
            row_number=1,
            labour="",
            spares="7.63",
        )
        self.assertEqual(track_bill_total(small), 9.0)
        # A rupee of rounding on a large inclusive total stays with Labour+Spares.
        rounded = Record(
            source="tracksheet",
            branch="Aluva",
            on=date(2026, 11, 12),
            financial_year="2026-27",
            job_card="007357",
            vehicle="KL32Q5712",
            customer="Arun",
            bill="6484",
            amount="1,413",
            voucher_type="",
            status="Delivered",
            service="Repair",
            adviser="",
            row_number=1,
            labour="914",
            spares="498",
        )
        self.assertEqual(track_bill_total(rounded), 1412.0)

    def test_semicolon_in_party_name_keeps_chain_lubrication(self):
        """Bill 6004: party ledger is ``KL; 42Z 3312``, then the other ledgers."""
        ledgers = (
            "MANAGING PARTNER - KL; 42Z 3312, SERVICE-GST, CHAIN LUBRICATION (VAS), "
            "Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, "
            "Output-CGST 9%-Labour, Adjust A/C"
        )
        ledamts = "1,469.83, 1,045.62, 200.00, 94.10, 94.10, 18.00, 18.00, 0.01"
        names = split_name_list(ledgers)
        self.assertEqual(names[0], "MANAGING PARTNER - KL; 42Z 3312")
        self.assertIn("CHAIN LUBRICATION (VAS)", names)
        self.assertEqual(len(names), 8)
        parts = ledger_fill_parts(ledgers, ledamts, party_name="MANAGING PARTNER")
        self.assertEqual(parts["labour"], 200.0)
        self.assertEqual(parts["spares"], 1045.62)
        self.assertEqual(parts["total"], 1469.83)
        self.assertEqual(parts["vas"], ["Chain Lube"])
        stored = (
            "MANAGING PARTNER - KL; 42Z 3312\n"
            "SERVICE-GST\n"
            "CHAIN LUBRICATION (VAS)"
        )
        self.assertEqual(split_name_list(stored)[0], "MANAGING PARTNER - KL; 42Z 3312")
        self.assertEqual(split_name_list("Paid Service; RSA"), ["Paid Service", "RSA"])

    def test_classify_includes_grand_total(self):
        items = "CABLE A, CABLE B, BULB"
        ledgers = (
            "ARUN AC KL32Q5712, SERVICE-GST, LABOUR CHARGE, CHAIN LUBRICATION (VAS), "
            "Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, Output-CGST 9%-Labour, Adjust A/C"
        )
        ledamts = "1413.48, 422.87, 555.00, 220.00, 38.06, 38.06, 69.75, 69.75, 0.01"
        classified = classify_voucher(items, ledgers, ledamts)
        self.assertEqual(classified["spares"], "498.99")
        self.assertEqual(classified["labour"], "914.50")
        self.assertTrue(totals_match(1413.48, classified["grand_total_value"]))
        self.assertIn("CHAIN LUBE", classified["vas"].upper())

    def test_classify_with_thousand_commas_in_ledamts(self):
        items = "CABLE A, CABLE B, BULB"
        ledgers = (
            "ARUN AC KL32Q5712, SERVICE-GST, LABOUR CHARGE, CHAIN LUBRICATION (VAS), "
            "Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, Output-CGST 9%-Labour, Adjust A/C"
        )
        # Real Tally FullList often includes thousand separators — must not break pairing.
        ledamts = "1,413.48,422.87,555.00,220.00,38.06,38.06,69.75,69.75,0.01"
        classified = classify_voucher(items, ledgers, ledamts)
        self.assertEqual(classified["labour"], "914.50")
        self.assertEqual(classified["spares"], "498.99")
        self.assertTrue(totals_match(1412, classified["grand_total_value"]))

    def test_spaced_negative_amounts_keep_their_sign(self):
        self.assertEqual(
            split_amount_list("722, 680, -68, 55, 55, -0.10"),
            ["722", "680", "-68", "55", "55", "-0.10"],
        )

    def test_service_bill_pretax_labour_and_vas_name(self):
        parts = ledger_fill_parts(
            "SULAIMAN - KL 41R 4406, ANTI RUST COATING (VAS), DISCOUNT ON LABOUR, CGST, SGST, ROUNDOFF",
            "722, 680, -68, 55, 55, -0.10",
            service_bill=True,
        )
        self.assertEqual(parts["labour"], 612)
        self.assertEqual(parts["spares"], 0)
        self.assertEqual(parts["total"], 722)
        self.assertEqual(parts["vas"], ["Anti-Rust"])

    def test_a_customer_without_a_vehicle_number_is_the_total(self):
        parts = ledger_fill_parts(
            "MARTIN K V, SERVICE-GST, LABOUR CHARGE, "
            "Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, Output-CGST 9%-Labour",
            "698.68, 389.10, 203.00, 35.02, 35.02, 18.27, 18.27",
        )
        self.assertEqual(parts["labour"], 203)
        self.assertEqual(parts["spares"], 389.10)
        self.assertEqual(parts["total"], 698.68)
        self.assertEqual(parts["vas"], [])

    def test_two_ledgers_that_both_balance_stay_in_labour(self):
        parts = ledger_fill_parts(
            "HONDA BIGWING, OTHER SIDE",
            "19930.26, 19930.26",
        )
        self.assertEqual(parts["labour"], 39860.52)
        self.assertEqual(parts["total"], 0)

    def test_a_positive_discount_still_reduces_labour(self):
        parts = ledger_fill_parts(
            "SANOJ - KL 41W 1466, TEFLON COATING (VAS), DISCOUNT ON LABOUR, AMC(SERVICE) (VAS), CGST, SGST, ROUNDOFF",
            "1,902.00, 680.00, 68.00, 1,000.00, 145.08, 145.08, 0.16",
        )
        self.assertEqual(parts["labour"], 1612)
        self.assertEqual(parts["total"], 1902)
        self.assertEqual(parts["vas"], ["Teflon", "AMC"])

    def test_paid_service_without_amount_is_not_vas(self):
        parts = ledger_fill_parts(
            "SULAIMAN - KL 41R 4406, SERVICE-GST, LABOUR CHARGE, Paid Service, "
            "Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, Output-CGST 9%-Labour, Adjust A/C",
            "7524.79, 3622.94, 2754, 0, 326.07, 326.07, 247.86, 247.86, -30.01",
        )
        self.assertEqual(parts["labour"], 2754)
        self.assertEqual(parts["spares"], 3622.94)
        self.assertEqual(parts["total"], 7524.79)
        self.assertEqual(parts["vas"], [])

    def test_insurance_bill_uses_party_total_and_accidental_repairs_as_labour(self):
        parts = ledger_fill_parts(
            "SHIRIRAM GENERAL INSURANCE CO.LTD, SERVICE-GST, ACCIDENTAL REPAIRS, "
            "Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, Output-CGST 9%-Labour, Adjust A/C",
            "37893.55, 21413.17, 10700, 1927.20, 1927.20, 963, 963, -0.02",
            party_name="SHIRIRAM GENERAL INSURANCE CO.LTD",
        )
        self.assertEqual(parts["spares"], 21413.17)
        self.assertEqual(parts["labour"], 10700)
        self.assertEqual(parts["unknown"], [])
        self.assertEqual(parts["total"], 37893.55)
        self.assertEqual(parts["vas"], [])

    def test_tamil_nadu_party_is_the_bill_total_not_labour(self):
        parts = ledger_fill_parts(
            "KANNAN-TN 99 Q 1580, SERVICE-GST, LABOUR CHARGE, Paid Service, "
            "Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, Output-CGST 9%-Labour",
            "5340.74, 2681.08, 1845, 0, 241.28, 241.28, 166.05, 166.05",
        )
        self.assertEqual(parts["labour"], 1845)
        self.assertEqual(parts["spares"], 2681.08)
        self.assertEqual(parts["total"], 5340.74)
        self.assertEqual(parts["vas"], [])

    def test_tamil_nadu_service_bill_keeps_the_customer_line_out_of_labour(self):
        parts = ledger_fill_parts(
            "KANNAN-TN 99 Q 1580, SILENCER COATING (VAS), TEFLON COATING (VAS), CGST, SGST",
            "1444, 700, 524.40, 109.80, 109.80",
            service_bill=True,
        )
        self.assertEqual(parts["total"], 1444)
        self.assertEqual(parts["labour"], 1224.40)
        self.assertEqual(parts["vas"], ["Silencer Coating", "Teflon"])

    def test_ayana_service_ledgers(self):
        parts = ledger_fill_parts(
            "AYANA - KL 07AB 1234, SERVICE-GST, LABOR CHARGES, AMC(SERVICE) (VAS), EXTENDED WARRANTY PLUS(VAS)",
            "8172.56, 2609.34, 2142, 1000, 1174.58",
        )
        self.assertEqual(parts["labour"], 4316.58)
        self.assertEqual(parts["spares"], 2609.34)
        self.assertEqual(parts["total"], 8172.56)
        self.assertEqual(parts["vas"], ["AMC", "EW+"])
        self.assertEqual(parts["unknown"], [])

    def test_phone_pay_without_a_vehicle_is_the_bill_total(self):
        classified = classify_voucher(
            "CABLE COMP RR BRA 43450K0PD01",
            "Phone Pay, GST-SALES-PARTS, SGST, CGST, ROUNDOFF",
            "794.00,672.89,60.56,60.56,0.01",
            party_name="Phone Pay",
        )
        self.assertEqual(classified["grand_total"], "794")
        self.assertEqual(classified["labour"], "")
        self.assertEqual(classified["spares"], "")

    def test_a_customer_line_of_zero_stays_zero(self):
        classified = classify_voucher(
            "",
            "Phone Pay, ROUNDOFF",
            "0,0",
            party_name="Phone Pay",
        )
        self.assertEqual(classified["grand_total"], "0")

    def test_comma_in_a_customer_name_stays_one_party_line(self):
        names = {
            "VINCY JUSTIN , - KL 41R 9959": "VINCY JUSTIN, - KL 41R 9959",
            "SANJU S NAIR , - KL 41N 9289": "SANJU S NAIR, - KL 41N 9289",
            "GAUTHAM KRISHNA , KL 51Q 2138": "GAUTHAM KRISHNA, KL 51Q 2138",
            "DR, THAMJEED - KL 41E 1192": "DR, THAMJEED - KL 41E 1192",
            "FR. DR, JOSEPH - KL 41C 8368": "FR. DR, JOSEPH - KL 41C 8368",
            "FR, RAPHIE - KL 41F 5310": "FR, RAPHIE - KL 41F 5310",
        }
        for raw, restored in names.items():
            self.assertEqual(split_name_list(raw + ", SERVICE-GST"), [restored, "SERVICE-GST"])

        hirise = ledger_fill_parts(
            "VINCY JUSTIN , - KL 41R 9959, SERVICE-GST, LABOUR CHARGE, Paid Service, "
            "Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, "
            "Output-CGST 9%-Labour, Adjust A/C",
            "5,911.00, 2,804.31, 2,205.00, 0.00, 252.38, 252.38, 198.45, 198.45, 0.03",
        )
        self.assertFalse(hirise["unreadable"])
        self.assertEqual(hirise["labour"], 2205)
        self.assertEqual(hirise["spares"], 2804.31)
        self.assertEqual(hirise["total"], 5911)
        self.assertEqual(hirise["vas"], [])

        amc = ledger_fill_parts(
            "VINCY JUSTIN , - KL 41R 9959, AMC(SERVICE) (VAS), CGST, SGST, ROUNDOFF",
            "1,180.00, 1,000.00, 90.00, 90.00, 0.00",
        )
        self.assertFalse(amc["unreadable"])
        self.assertEqual(amc["labour"], 1000)
        self.assertEqual(amc["spares"], 0)
        self.assertEqual(amc["total"], 1180)
        self.assertEqual(amc["vas"], ["AMC"])

        labour_name = split_name_list(
            "RAHUL - KL 07AB 1234, BOLT, CHAIN ADJUSTING, SERVICE-GST"
        )
        self.assertEqual(
            labour_name,
            ["RAHUL - KL 07AB 1234", "BOLT", "CHAIN ADJUSTING", "SERVICE-GST"],
        )
        shifted = ledger_fill_parts(
            "RAHUL - KL 07AB 1234, BOLT, CHAIN ADJUSTING, SERVICE-GST",
            "1500, 200, 800",
        )
        self.assertTrue(shifted["unreadable"])

    def test_a_real_comma_ledger_is_joined_when_the_count_is_short(self):
        set_comma_ledgers(
            [
                "BOLT, CHAIN ADJUSTING",
                "EVM MOTORS, Trivandrum",
                "ADARSH, GOGUL , ANAKA , RUPAK HO PDI",
            ]
        )
        try:
            bolt = ledger_fill_parts(
                "RAHUL - KL 07AB 1234, BOLT, CHAIN ADJUSTING, SERVICE-GST",
                "1500, 200, 800",
            )
            self.assertFalse(bolt["unreadable"])
            self.assertEqual(bolt["labour"], 200)
            self.assertEqual(bolt["spares"], 800)
            self.assertEqual(bolt["total"], 1500)
            self.assertEqual(bolt["vas"], [])

            already = ledger_fill_parts(
                "LABOUR CHARGE, EVM MOTORS, Trivandrum",
                "40, 10, 15",
                party_name="SOMEONE ELSE",
            )
            self.assertFalse(already["unreadable"])
            self.assertEqual(already["labour"], 65)
            self.assertEqual(already["total"], 0)

            party = ledger_fill_parts(
                "EVM MOTORS , Trivandrum, SERVICE-GST, LABOUR CHARGE",
                "5000, 1000, 2000",
                party_name="EVM MOTORS, Trivandrum",
            )
            self.assertFalse(party["unreadable"])
            self.assertEqual(party["labour"], 2000)
            self.assertEqual(party["spares"], 1000)
            self.assertEqual(party["total"], 5000)

            many = split_name_list(
                "ADARSH, GOGUL , ANAKA , RUPAK HO PDI, SERVICE-GST"
            )
            self.assertEqual(len(many), 5)
            filled = ledger_fill_parts(
                "ADARSH, GOGUL , ANAKA , RUPAK HO PDI, LABOUR CHARGE",
                "800, 300",
                party_name="ADARSH, GOGUL , ANAKA , RUPAK HO PDI",
            )
            self.assertFalse(filled["unreadable"])
            self.assertEqual(filled["labour"], 300)
            self.assertEqual(filled["total"], 800)
        finally:
            set_comma_ledgers([])

    def test_angamaly_comma_ledgers_rejoin_when_the_count_is_short(self):
        set_comma_ledgers(
            [
                "LEVER ASSY., R. HANDLE",
                "FORK SUB ASSY., FR.(DENTING /PAINTING)",
                "PROTECTOR COMP., MUFFLER",
            ]
        )
        try:
            amos = ledger_fill_parts(
                "AMOS KL21M5285, SERVICE-GST, LABOUR CHARGE, Paid Service, "
                "CARBURETOR-OVERHAUL, LEVER ASSY., R. HANDLE, Output-SGST 9%, "
                "Output-CGST 9%, Output-SGST 9%-Labour, Output-CGST 9%-Labour, Adjust A/C",
                "3,212.84, 1,195.75, 784.00, 330.00, 318.00, 95.00, 107.62, 107.62, "
                "137.43, 137.43, 0.01",
                party_name="AMOS KL21M5285",
            )
            self.assertFalse(amos["unreadable"])
            self.assertEqual(amos["labour"], 1527)
            self.assertEqual(amos["spares"], 1195.75)
            self.assertEqual(amos["total"], 3212.84)

            sincy = ledger_fill_parts(
                "SINCY-KL 64 D 9195, SERVICE-GST, FORK SUB ASSY., FR.(DENTING /PAINTING)",
                "1000, 400, 635",
                party_name="SINCY-KL 64 D 9195",
            )
            self.assertFalse(sincy["unreadable"])
            self.assertEqual(sincy["labour"], 635)
            self.assertEqual(sincy["spares"], 400)
            self.assertEqual(sincy["total"], 1000)

            lemin = ledger_fill_parts(
                "LEMIN MATHEW-KL63J8623, PROTECTOR COMP., MUFFLER, SERVICE-GST",
                "800, 179.48, 200",
                party_name="LEMIN MATHEW-KL63J8623",
            )
            self.assertFalse(lemin["unreadable"])
            self.assertEqual(lemin["labour"], 179.48)
            self.assertEqual(lemin["spares"], 200)
            self.assertEqual(lemin["total"], 800)
        finally:
            set_comma_ledgers([])

    def test_washing_ledger_stays_one_labour_line(self):
        parts = ledger_fill_parts(
            "RAHUL - KL 07AB 1234, WASHING, CLEANING & POLISHING CHARGES, LABOR CHARGES, SERVICE-GST",
            "1500, 150, 400, 800",
        )
        self.assertFalse(parts["unreadable"])
        self.assertEqual(parts["labour"], 550)
        self.assertEqual(parts["spares"], 800)
        self.assertEqual(parts["total"], 1500)
        self.assertEqual(parts["vas"], [])

    def test_teflon_rg_is_outside_and_plain_teflon_is_not(self):
        plain = ledger_fill_parts(
            "RAHUL - KL 07AB 1234, TEFLON COATING (VAS)",
            "1524, 524",
        )
        outside = ledger_fill_parts(
            "RAHUL - KL 07AB 1234, TEFLON COATING (VAS) - RG",
            "1524, 524",
        )
        self.assertEqual(plain["vas"], ["Teflon"])
        self.assertEqual(outside["vas"], ["Teflon (Outside)"])

    def test_amc_and_chain_lubrication_map_to_tracksheet_words(self):
        service = ledger_fill_parts(
            "SANOJ - KL 41W 1466, AMC(SERVICE) (VAS)",
            "1180, 1000",
        )
        self.assertEqual(service["vas"], ["AMC"])

        chain = ledger_fill_parts(
            "MAX LE KL34J9316, SERVICE-GST, CHAIN LUBRICATION (VAS)",
            "1,561.17, 1,110.03, 213.00",
            party_name="MAX LE KL34J9316",
        )
        self.assertEqual(chain["labour"], 213)
        self.assertEqual(chain["spares"], 1110.03)
        self.assertEqual(chain["vas"], ["Chain Lube"])
        lubrication = ledger_fill_parts(
            "SURAJ KL41T7635, CHAIN LUBRICATION (VAS)",
            "500, 191.70",
        )
        self.assertEqual(lubrication["vas"], ["Chain Lube"])

        decision = decide_vas("AMC", ["AMC"])
        self.assertEqual(decision["removal"], [])
        self.assertEqual(decision["proposed"], ["AMC"])

    def test_a_misspelt_ledger_is_labour_and_not_vas(self):
        parts = ledger_fill_parts(
            "ANU-KL 63 L 7316, ANTI RUST COTTING, CGST, SGST",
            "800, 677.97, 61.02, 61.01",
        )
        self.assertEqual(parts["labour"], 677.97)
        self.assertEqual(parts["vas"], [])
        self.assertEqual(parts["unknown"], [])

    def test_zero_mapped_ledger_adds_no_word(self):
        parts = ledger_fill_parts(
            "RAHUL - KL 07AB 1234, AMC(SERVICE) (VAS)",
            "0, 0",
        )
        self.assertEqual(parts["vas"], [])

    def test_card_keeps_staff_words_and_adds_the_billed_option(self):
        decision = decide_vas("Mileage Tuning", ["AMC", "EW+"])
        self.assertEqual(decision["proposed"], ["Mileage Tuning", "AMC", "EW+"])
        self.assertEqual(decision["added"], ["AMC", "EW+"])
        self.assertEqual(decision["removal"], [])

    def test_plain_and_outside_are_not_swapped(self):
        decision = decide_vas("Teflon", ["Teflon (Outside)"])
        self.assertEqual(decision["proposed"], ["Teflon"])
        self.assertEqual(decision["added"], [])
        self.assertEqual(decision["removal"], [])
        self.assertIn("not swapped", decision["conflicts"][0])

    def test_a_missing_billed_word_is_kept_for_review(self):
        decision = decide_vas("AMC, Mileage Tuning", [])
        self.assertEqual(decision["proposed"], ["AMC", "Mileage Tuning"])
        self.assertEqual(decision["removal"], ["AMC"])

    def test_a_raw_ledger_name_on_the_card_is_the_same_option(self):
        decision = decide_vas("AMC(SERVICE) (VAS)", ["AMC"])
        self.assertEqual(decision["proposed"], ["AMC"])
        self.assertEqual(decision["added"], [])
        self.assertFalse(decision["spelling_ok"])

    def test_a_card_word_the_field_rejects_is_named(self):
        decision = decide_vas("Paid Service, Chain Lube", ["Chain Lube"])
        self.assertEqual(decision["rejected"], ["Paid Service"])
        self.assertEqual(decision["proposed"], ["Chain Lube"])

    def test_keep_leaves_a_rejected_word_and_adds_the_compare_word(self):
        self.assertEqual(
            merge_kept_vas("Paid Service", "Chain Lube"),
            "Paid Service, Chain Lube",
        )
        self.assertEqual(merge_kept_vas("RSA", ""), "RSA")
        self.assertEqual(merge_kept_vas("AMC(SERVICE) (VAS)", "AMC"), "AMC(SERVICE) (VAS)")
        self.assertEqual(merge_kept_vas("Chain Lube, RSA", "Chain Lube"), "Chain Lube, RSA")


if __name__ == "__main__":
    unittest.main()
