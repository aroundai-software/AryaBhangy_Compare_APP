import tempfile
import unittest
from datetime import date
from pathlib import Path

from compare.engine import (
    ADDED,
    BOTH_MATCH,
    CHECK,
    KEEP,
    NOT_MATCHING,
    ONE_MATCH,
    REMOVED,
    compare,
)

# Human-facing action labels used in Excel / UI.
assert ADDED == "Added to track"
assert REMOVED == "Removed from tracksheet"
from compare.load import load_tally
from compare.normalize import (
    bill_compare_key,
    is_service_bill,
    job_card,
    loose_plate,
    vehicle_cell,
    vehicle_in_text,
)
from compare.tally_gateway import _record_from_bill, _vouchers_from_xml
from compare.records import Record
from compare.sample_tally import write_sample


def record(**kwargs):
    values = dict(
        source="tracksheet",
        branch="Aluva",
        on=date(2026, 11, 10),
        financial_year="2026-27",
        job_card="002846",
        vehicle="KL63L4643",
        customer="Basil Baby",
        bill="",
        amount="",
        voucher_type="",
        status="Received",
        service="FREE 02",
        adviser="Delsy Anil",
        row_number=2,
    )
    values.update(kwargs)
    return Record(**values)


class NormalizeTests(unittest.TestCase):
    def test_job_card_from_the_forms_we_have_seen(self):
        self.assertEqual(job_card("JC-KL100001-02-2627-007063"), "007063")
        self.assertEqual(
            job_card("Jobcard No : JC-KL100001-02-2627-007050, Jobcard Date : 5-Nov-26, Customer Name : ANWAR SADATH V S"),
            "007050",
        )
        self.assertEqual(job_card("6908/26"), "006908")
        self.assertEqual(job_card("6908/26 dt. 31-Oct-26"), "006908")
        self.assertEqual(job_card("2846"), "002846")
        self.assertEqual(job_card("HO/SS1690/26-27"), "")

    def test_a_zero_in_the_letter_place_is_kept_as_registration_text(self):
        party = "NAJEEM  - KL  44 0P 3067"
        self.assertEqual(vehicle_in_text(party), "")
        self.assertEqual(loose_plate(party), "KL440P3067")
        self.assertEqual(loose_plate("KL440P3067"), "KL440P3067")
        self.assertEqual(loose_plate("KL44P3067"), "")
        self.assertEqual(loose_plate("JC-KL100001-02-2627-004696"), "")

    def test_vehicle_cleanup(self):
        self.assertEqual(vehicle_cell("KL 41W 2782"), "KL41W2782")
        self.assertEqual(vehicle_in_text("MATHAI - KL 41W 2782"), "KL41W2782")
        self.assertEqual(vehicle_in_text("Anwar SADATH - KL 41X 9816"), "KL41X9816")
        self.assertEqual(vehicle_in_text("MOHANAN -KL07DE2963"), "KL07DE2963")
        self.assertEqual(vehicle_in_text("JAIN KL 07 CT 7306"), "KL07CT7306")
        self.assertEqual(vehicle_cell("KL07DE5812"), "KL07DE5812")
        # Tally often spaces letter series: "KA 19 H J 0759" (JC 7089 case).
        self.assertEqual(
            vehicle_in_text("RAINA - KA 19 H J 0759"),
            "KA19HJ0759",
        )
        self.assertEqual(vehicle_cell("RAINA - KA 19 H J 0759"), "KA19HJ0759")
        self.assertEqual(vehicle_in_text("KA 19 H J 0759"), "KA19HJ0759")
        self.assertEqual(vehicle_in_text("KL 07 D G 8234"), "KL07DG8234")
        self.assertEqual(vehicle_in_text("KA-19-HJ-0759"), "KA19HJ0759")
        # Tally party ledgers use a semicolon or colon before the plate.
        self.assertEqual(vehicle_in_text("MANAGING PARTNER - KL; 42Z 3312"), "KL42Z3312")
        self.assertEqual(vehicle_in_text("MANAGING PARTNER - KL: 42Z 3312"), "KL42Z3312")
        self.assertEqual(vehicle_cell("MANAGING PARTNER - KL; 42Z 3312"), "KL42Z3312")
        # Must not keep party name stuck to the reg.
        self.assertEqual(vehicle_cell("RAINAKA19HJ0759"), "KA19HJ0759")
        self.assertNotEqual(vehicle_cell("RAINA - KA 19 H J 0759"), "RAINAKA19HJ0759")
        # No letter series. The sheet stores KL42579 and Tally writes KL 42 579.
        self.assertEqual(vehicle_in_text("RAGHU-KL 42 579"), "KL42579")
        self.assertEqual(vehicle_in_text("KL 42 579"), "KL42579")
        self.assertEqual(vehicle_cell("KL42579"), "KL42579")
        self.assertEqual(vehicle_in_text("JC-KL100001-02-2627-005585"), "")
        self.assertEqual(vehicle_in_text("22BH1231B"), "22BH1231B")
        self.assertEqual(vehicle_in_text("22 BH 1231 B"), "22BH1231B")
        self.assertEqual(vehicle_cell("22BH1231B"), "22BH1231B")
        self.assertEqual(vehicle_in_text("RIJO RAJAN 22BH1231B"), "22BH1231B")
        self.assertEqual(vehicle_cell("RIJO RAJAN 22BH1231B"), "22BH1231B")
        self.assertNotEqual(vehicle_cell("RIJO RAJAN 22BH1231B"), "AN22BH1231")

    def test_tally_bill_line_uses_narration_and_party_name(self):
        text = """<BILLS><BILL>
          <DATE>5-Nov-26</DATE>
          <VCHNO>KL10000126006234</VCHNO>
          <PARTY>Anwar SADATH - KL 41X 9816</PARTY>
          <NARR>Jobcard No : JC-KL100001-02-2627-007050, Jobcard Date : 5-Nov-26</NARR>
          <ITEMS>3M CARBON CLEANER  08307-3M
RUBBER, MOUNT 90543MV9670
WASHER,12MM DRAIN 9410912000</ITEMS>
        </BILL></BILLS>"""
        records = _vouchers_from_xml(text)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].job_card, "007050")
        self.assertEqual(records[0].vehicle, "KL41X9816")
        self.assertEqual(records[0].bill, "KL10000126006234")
        self.assertEqual(
            records[0].items,
            "3M CARBON CLEANER 08307-3M\n"
            "RUBBER, MOUNT 90543MV9670\n"
            "WASHER,12MM DRAIN 9410912000",
        )


class EngineTests(unittest.TestCase):
    def test_matching_job_with_a_missing_tracksheet_bill_is_added(self):
        track = [record(bill="")]
        tally = [record(source="tally", bill="HO/SS1690/26-27", amount="1,180", voucher_type="AMC")]
        result = compare(track, tally)
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.count(REMOVED), 0)
        self.assertEqual(result.count(CHECK), 0)

    def test_matching_job_with_a_tracksheet_bill_missing_in_tally_is_removed(self):
        track = [record(bill="2419")]
        tally = [record(source="tally", bill="")]
        result = compare(track, tally)
        self.assertEqual(result.count(REMOVED), 1)
        self.assertEqual(result.count(ADDED), 0)

    def test_one_different_column_is_added_and_the_same_columns_are_no_change(self):
        same = compare(
            [record(bill="6400", labour="259.60", spares="1,293.83", amount="1,553.43", vas="Mileage Tuning, Chain Lube", items="ENGINE OIL\nO RING")],
            [record(source="tally", bill="KL10000126006400", labour="259.60", spares="1293.83", amount="1553.43", vas="CHAIN LUBRICATION (VAS)", items="O RING\nENGINE OIL")],
        )
        self.assertEqual(same.count(KEEP), 1)
        items_only = compare(
            [record(bill="6400", labour="259.60", spares="1,293.83", amount="1,553.43", vas="Chain Lube", items="ENGINE OIL")],
            [record(source="tally", bill="KL10000126006400", labour="259.60", spares="1,293.83", amount="1,553.43", vas="Chain Lube", items="ENGINE OIL\nO RING")],
        )
        self.assertEqual(items_only.count(KEEP), 1)
        self.assertNotIn("Items differs", items_only.outcomes[0].reason)
        changed = compare(
            [record(bill="6400", labour="100", spares="1,293.83", amount="1,553.43", vas="Chain Lube", items="ENGINE OIL")],
            [record(source="tally", bill="KL10000126006400", labour="259.60", spares="1,293.83", amount="1,553.43", vas="Chain Lube", items="ENGINE OIL\nO RING")],
        )
        self.assertEqual(changed.count(ADDED), 1)
        self.assertIn("Labour differs", changed.outcomes[0].reason)
        self.assertNotIn("Items differs", changed.outcomes[0].reason)

    def test_items_saved_on_the_tracksheet_are_read_back(self):
        from compare.tracksheet_site import _record

        saved = _record(
            {
                "JC Number": "006719",
                "Date": "2026-10-26",
                "Registration": "TN99Q1580",
                "Bill Number": "5973",
                "Labour": 3341,
                "Spares": 2681.08,
                "Bill Amount": 6784.74,
                "VAS Canvassed": [{"id": 1, "value": "Silencer Coating"}],
                "Items": "SCOOTER OIL\nWASHER,12MM DRAIN 9410912000",
            },
            1,
        )
        self.assertEqual(saved.items, "SCOOTER OIL\nWASHER,12MM DRAIN 9410912000")
        tally = record(
            source="tally",
            job_card="006719",
            vehicle="TN99Q1580",
            on=date(2026, 10, 27),
            bill="KL10000126005973",
            labour="3,341",
            spares="2,681.08",
            amount="6,784.74",
            vas="Silencer Coating",
            items="WASHER,12MM DRAIN 9410912000\nSCOOTER OIL",
        )
        result = compare([saved], [tally])
        self.assertEqual(result.count(KEEP), 1)
        self.assertEqual(result.count(ADDED), 0)

    def test_different_bill_numbers_are_added(self):
        track = [record(bill="2419")]
        tally = [record(source="tally", bill="HO/SS1690/26-27")]
        result = compare(track, tally)
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.count(CHECK), 0)
        self.assertEqual(result.count(REMOVED), 0)
        self.assertIn("Bill #", result.outcomes[0].reason)

    def test_same_bill_is_kept(self):
        track = [record(bill="HO/SS1690/26-27")]
        tally = [record(source="tally", bill="HO/SS1690/26-27")]
        result = compare(track, tally)
        self.assertEqual(result.count(KEEP), 1)
        self.assertEqual(result.count(ADDED), 0)
        self.assertEqual(result.count_category(BOTH_MATCH), 1)

    def test_hirise_voucher_last_four_matches_tracksheet_bill(self):
        self.assertEqual(bill_compare_key("KL10000126006515"), "6515")
        track = [record(bill="6515")]
        tally = [record(source="tally", bill="KL10000126006515", amount="2,500")]
        result = compare(track, tally)
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.count(CHECK), 0)
        self.assertEqual(result.count_category(NOT_MATCHING), 1)

    def test_bill_match_missing_vas_is_added(self):
        track = [record(bill="6400", vas="Chain Lube", labour="259", spares="1293")]
        tally = [
            record(
                source="tally",
                bill="KL10000126006400",
                vas="CHAIN LUBRICATION (VAS), RSA",
                labour="259.60",
                spares="1,293.83",
            )
        ]
        result = compare(track, tally)
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.outcomes[0].vas, "Chain Lube")
        self.assertNotIn("RSA", result.outcomes[0].vas)

    def test_before_20_dec_a_missing_ledger_stays_on_the_card(self):
        money = dict(labour="100", spares="200", amount="300")
        track = [record(bill="6400", vas="Chain Lube, Teflon", on=date(2026, 11, 10), **money)]
        tally = [
            record(
                source="tally",
                bill="KL10000126006400",
                vas="CHAIN LUBRICATION (VAS), ANTI RUST COATING (VAS)",
                on=date(2026, 11, 10),
                **money,
            )
        ]
        result = compare(track, tally)
        row = result.outcomes[0]
        self.assertEqual(row.mark, ADDED)
        self.assertEqual(row.vas, "Chain Lube, Teflon, Anti-Rust")
        self.assertEqual(row.sheet_vas, "Chain Lube, Teflon")
        self.assertEqual(row.tally_vas, "Chain Lube, Anti-Rust")
        self.assertNotIn("kept for review", row.reason)

    def test_before_20_dec_an_unbilled_vas_alone_is_no_change(self):
        money = dict(labour="100", spares="200", amount="300")
        track = [record(bill="6400", vas="Teflon", on=date(2026, 11, 10), **money)]
        tally = [record(source="tally", bill="KL10000126006400", vas="", on=date(2026, 11, 10), **money)]
        result = compare(track, tally)
        row = result.outcomes[0]
        self.assertEqual(row.mark, KEEP)
        self.assertEqual(row.vas, "Teflon")
        self.assertNotIn("kept for review", row.reason)

    def test_from_20_dec_an_unbilled_vas_is_removed(self):
        money = dict(labour="100", spares="200", amount="300")
        track = [record(bill="6400", vas="Chain Lube, Teflon", on=date(2026, 12, 22), **money)]
        tally = [
            record(
                source="tally",
                bill="KL10000126006400",
                vas="CHAIN LUBRICATION (VAS), ANTI RUST COATING (VAS)",
                on=date(2026, 12, 22),
                **money,
            )
        ]
        result = compare(track, tally)
        row = result.outcomes[0]
        self.assertEqual(row.mark, ADDED)
        self.assertEqual(row.vas, "Chain Lube, Anti-Rust")
        self.assertNotIn("Teflon", row.vas)
        self.assertNotIn("kept for review", row.reason)

    def test_a_bill_before_20_dec_keeps_the_card_vas_when_another_bill_is_later(self):
        track = [record(bill="6400", vas="Chain Lube, Teflon", on=date(2026, 11, 10))]
        tally = [
            record(
                source="tally",
                bill="KL10000126006400",
                vas="CHAIN LUBRICATION (VAS), ANTI RUST COATING (VAS)",
                on=date(2026, 11, 10),
            ),
            record(
                source="tally",
                bill="KL10000126006401",
                vas="",
                on=date(2026, 12, 22),
            ),
        ]
        result = compare(track, tally)
        row = result.outcomes[0]
        self.assertEqual(row.vas, "Chain Lube, Teflon, Anti-Rust")
        self.assertNotIn("kept for review", row.reason)

    def test_from_20_dec_a_staff_word_stays(self):
        money = dict(labour="100", spares="200", amount="300")
        track = [record(bill="6400", vas="Mileage Tuning, Teflon", on=date(2026, 12, 22), **money)]
        tally = [
            record(
                source="tally",
                bill="KL10000126006400",
                vas="CHAIN LUBRICATION (VAS)",
                on=date(2026, 12, 22),
                **money,
            )
        ]
        result = compare(track, tally)
        row = result.outcomes[0]
        self.assertEqual(row.mark, ADDED)
        self.assertEqual(row.vas, "Mileage Tuning, Chain Lube")

    def test_plain_and_outside_are_not_swapped_after_20_dec(self):
        money = dict(labour="100", spares="200", amount="300")
        track = [record(bill="6400", vas="Teflon", on=date(2026, 12, 22), **money)]
        tally = [
            record(
                source="tally",
                bill="KL10000126006400",
                vas="TEFLON COATING (VAS) - RG",
                on=date(2026, 12, 22),
                **money,
            )
        ]
        result = compare(track, tally)
        row = result.outcomes[0]
        self.assertEqual(row.mark, CHECK)
        self.assertEqual(row.vas, "Teflon")
        self.assertIn("not swapped", row.reason)

    def test_a_bill_with_no_date_does_not_remove_vas(self):
        money = dict(labour="100", spares="200", amount="300")
        track = [record(bill="6400", vas="Teflon", on=date(2026, 12, 22), **money)]
        tally = [record(source="tally", bill="KL10000126006400", vas="", on=None, **money)]
        result = compare(track, tally)
        row = result.outcomes[0]
        self.assertEqual(row.mark, KEEP)
        self.assertEqual(row.vas, "Teflon")

    def test_19_dec_keeps_an_unbilled_vas_and_20_dec_removes_it(self):
        money = dict(labour="100", spares="200", amount="300")
        before = compare(
            [record(bill="6400", vas="Teflon", on=date(2026, 12, 19), **money)],
            [record(source="tally", bill="KL10000126006400", vas="", on=date(2026, 12, 19), **money)],
        )
        self.assertEqual(before.outcomes[0].mark, KEEP)
        self.assertEqual(before.outcomes[0].vas, "Teflon")
        on_the_day = compare(
            [record(bill="6400", vas="Teflon", on=date(2026, 12, 20), **money)],
            [record(source="tally", bill="KL10000126006400", vas="", on=date(2026, 12, 20), **money)],
        )
        self.assertEqual(on_the_day.outcomes[0].mark, ADDED)
        self.assertEqual(on_the_day.outcomes[0].vas, "")

    def test_a_service_bill_date_counts_toward_the_20_dec_rule(self):
        money = dict(labour="100", spares="200", amount="300")
        kept = compare(
            [record(bill="6400", vas="Teflon", on=date(2026, 12, 19), **money)],
            [
                record(source="tally", bill="KL10000126006400", vas="", on=date(2026, 12, 19), **money),
                record(
                    source="tally",
                    voucher_type="SERVICE BILL -GST",
                    bill="HO/SS1/26-27",
                    vas="",
                    on=date(2026, 12, 22),
                    **money,
                ),
            ],
        )
        self.assertEqual(kept.outcomes[0].vas, "Teflon")
        removed = compare(
            [record(bill="6400", vas="Teflon", on=date(2026, 12, 20), **money)],
            [
                record(source="tally", bill="KL10000126006400", vas="", on=date(2026, 12, 20), **money),
                record(
                    source="tally",
                    voucher_type="SERVICE BILL -GST",
                    bill="HO/SS1/26-27",
                    vas="",
                    on=date(2026, 12, 22),
                    **money,
                ),
            ],
        )
        self.assertEqual(removed.outcomes[0].vas, "")

    def test_a_rejected_tracksheet_word_is_replaced_by_the_compare_vas(self):
        track = [record(bill="6400", vas="Chain Lube, RSA", labour="259.60", spares="1,293.83")]
        tally = [
            record(
                source="tally",
                bill="KL10000126006400",
                vas="CHAIN LUBRICATION (VAS)",
                labour="259.60",
                spares="1,293.83",
            )
        ]
        result = compare(track, tally)
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.count(CHECK), 0)
        self.assertEqual(result.outcomes[0].vas, "Chain Lube")
        self.assertIn("VAS differs", result.outcomes[0].reason)

    def test_an_empty_compare_vas_clears_a_rejected_tracksheet_word(self):
        track = [record(bill="6400", vas="Paid Service", labour="259.60", spares="1,293.83")]
        tally = [
            record(
                source="tally",
                bill="KL10000126006400",
                vas="",
                labour="259.60",
                spares="1,293.83",
            )
        ]
        result = compare(track, tally)
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.count(CHECK), 0)
        self.assertEqual(result.outcomes[0].vas, "")
        self.assertIn("VAS differs", result.outcomes[0].reason)

    def test_bill_totals_match_keeps_despite_labour_spares_split(self):
        # Same full bill (~1412 vs ~1413), different L/S packaging (e.g. Chain Lube in labour).
        track = [record(bill="6484", labour="914", spares="498", vas="Chain Lube")]
        tally = [
            record(
                source="tally",
                bill="KL10000126006484",
                labour="914.50",
                spares="498.99",
                vas="CHAIN LUBRICATION (VAS)",
            )
        ]
        result = compare(track, tally)
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.count(CHECK), 0)
        self.assertIn("Ready to fill", result.outcomes[0].reason)

    def test_rerun_after_write_is_no_change(self):
        # Write stored pretax labour and spares, and the with-GST total in Bill Amount.
        track = [
            record(
                job_card="005721",
                bill="5241",
                labour="600",
                spares="1,400.70",
                amount="2,360.82",
            )
        ]
        tally = [
            record(
                source="tally",
                job_card="005721",
                bill="KL10000125005241",
                amount="2,360.82",
                voucher_type="Hirise Invoice Service",
                ledgers="CUSTOMER - KL 63L 4643, SERVICE-GST, LABOUR CHARGE, Output-SGST 9%, Output-CGST 9%",
                ledamts="2360.82, 1400.70, 600, 180.06, 180.06",
            )
        ]
        result = compare(track, tally)
        self.assertEqual(result.count(KEEP), 1)
        self.assertEqual(result.count(ADDED), 0)
        self.assertEqual(result.outcomes[0].sheet_total, "2,360.82")
        self.assertEqual(result.outcomes[0].amount, "2,360.82")

    def test_parts_only_rerun_after_write_is_no_change(self):
        track = [
            record(
                job_card="005905",
                bill="5230",
                labour="",
                spares="723.06",
                amount="853.21",
            )
        ]
        tally = [
            record(
                source="tally",
                job_card="005905",
                bill="KL10000125005230",
                amount="853.21",
                voucher_type="Hirise Invoice Service",
                ledgers="CUSTOMER - KL 63L 4643, SERVICE-GST, Output-SGST 9%, Output-CGST 9%",
                ledamts="853.21, 723.06, 65.07, 65.08",
            )
        ]
        result = compare(track, tally)
        self.assertEqual(result.count(KEEP), 1)
        self.assertEqual(result.count(ADDED), 0)
        self.assertEqual(result.outcomes[0].sheet_total, "853.21")
        self.assertEqual(result.outcomes[0].amount, "853.21")

    def test_bill_totals_differ_is_check(self):
        track = [record(bill="6400", labour="914", spares="498")]
        tally = [
            record(
                source="tally",
                bill="KL10000126006400",
                labour="500",
                spares="400",
            )
        ]
        result = compare(track, tally)
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.count(CHECK), 0)
        self.assertIn("Ready to fill", result.outcomes[0].reason)
        row = result.outcomes[0]
        self.assertEqual(row.sheet_labour, "914")
        self.assertEqual(row.sheet_spares, "498")
        self.assertEqual(row.sheet_total, "1,412")
        self.assertEqual(row.sheet_bill, "6400")
        self.assertEqual(row.tally_labour, "500")
        self.assertEqual(row.tally_spares, "400")
        self.assertEqual(row.tally_total, "900")
        self.assertEqual(row.sheet_when, "10 Nov 2026")
        self.assertEqual(row.tally_when, "10 Nov 2026")

    def test_vouchers_table_built(self):
        tally = [
            record(source="tally", bill="KL10000126006400", items="ENGINE OIL 1", labour="100", spares="200")
        ]
        result = compare([record(bill="6400", labour="100", spares="200")], tally)
        voucher = result.vouchers[0]
        self.assertEqual(len(result.vouchers), 1)
        self.assertEqual(voucher.voucher_number, "KL10000126006400")
        self.assertTrue(voucher.has_job_card)
        self.assertEqual(voucher.job_card, "002846")
        self.assertEqual(voucher.job_card_row, "002846")
        self.assertEqual(voucher.status, "Matched")
        self.assertRegex(voucher.read_at, r"^\d{2} [A-Z][a-z]{2} \d{4} \d{2}:\d{2}$")
        self.assertEqual(result.outcomes[0].items, "ENGINE OIL 1")

    def test_voucher_without_a_tracksheet_card_is_no_job_card(self):
        tally = [record(source="tally", bill="KL10000126009999", job_card="009999")]
        result = compare([], tally)
        voucher = result.vouchers[0]
        self.assertEqual(voucher.status, "No job card")
        self.assertEqual(voucher.job_card, "009999")
        self.assertEqual(voucher.job_card_row, "")

    def test_categories_for_partial_and_one_sided(self):
        track = [record(bill="2419")]
        tally = [record(source="tally", bill="HO/SS1690/26-27")]
        result = compare(track, tally)
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.count_category(NOT_MATCHING), 1)

        only_tally = compare([], [record(source="tally", bill="KL10000126006234")])
        self.assertEqual(only_tally.count_category(NOT_MATCHING), 1)

        missing_bill = compare(
            [record(bill="")],
            [record(source="tally", bill="KL10000126006234", items="ENGINE OIL 1")],
        )
        self.assertEqual(missing_bill.count_category(NOT_MATCHING), 1)
        self.assertEqual(missing_bill.count(ADDED), 1)
        self.assertEqual(missing_bill.outcomes[0].track_bill, "6234")
        self.assertEqual(missing_bill.outcomes[0].items, "ENGINE OIL 1")
        self.assertIn("Bill # 6234", missing_bill.outcomes[0].reason)

    def test_same_job_card_on_two_vehicles_is_not_added_or_removed(self):
        track = [
            record(vehicle="KL63L4643", customer="Basil Baby", on=date(2026, 11, 16)),
            record(vehicle="KL63L4673", customer="Naity Joseph", adviser="Akhil", on=date(2026, 11, 10), row_number=3),
        ]
        tally = [record(source="tally", vehicle="KL63L4643", bill="HO/SS1690/26-27", on=date(2026, 11, 16))]
        result = compare(track, tally)
        self.assertEqual(result.count(ADDED), 0)
        self.assertEqual(result.count(REMOVED), 0)
        self.assertEqual(result.count(CHECK), 1)
        self.assertIn("different vehicle", result.outcomes[0].reason)
        voucher = result.vouchers[0]
        self.assertEqual(voucher.status, "Check manually")
        self.assertEqual(voucher.job_card_row, "002846")

    def test_tally_jc_without_vehicle_matches_unique_tracksheet_jc(self):
        """JC 007254-style: Tally has JC in narration but no reg → unique Tracksheet JC."""
        track = [
            record(
                job_card="007254",
                vehicle="KL41T0914",
                bill="6401",
                labour="239",
                spares="459",
                customer="MARTIN K V",
            )
        ]
        tally = [
            record(
                source="tally",
                job_card="007254",
                vehicle="",
                bill="KL10000126006401",
                labour="239.54",
                spares="459.14",
                amount="698.68",
                customer="MARTIN K V",
                items="ENGINE OIL\nO RING\nWASHER",
            )
        ]
        result = compare(track, tally)
        self.assertEqual(result.count(ADDED), 1)
        self.assertEqual(result.count(CHECK), 0)
        self.assertEqual(result.outcomes[0].vehicle, "KL41T0914")
        self.assertIn("only Tracksheet row", result.outcomes[0].reason)
        self.assertIn("ENGINE OIL", result.outcomes[0].items)

    def test_tally_jc_without_vehicle_stays_check_if_jc_on_two_track_vehicles(self):
        track = [
            record(job_card="007254", vehicle="KL41T0914", bill="6401", row_number=2),
            record(
                job_card="007254",
                vehicle="KL41T9999",
                bill="6402",
                customer="Other",
                row_number=3,
            ),
        ]
        tally = [
            record(
                source="tally",
                job_card="007254",
                vehicle="",
                bill="KL10000126006401",
                amount="698.68",
            )
        ]
        result = compare(track, tally)
        self.assertEqual(result.count(ADDED), 0)
        self.assertEqual(result.count(KEEP), 0)
        self.assertGreaterEqual(result.count(CHECK), 1)
        self.assertTrue(
            any("more than one vehicle" in o.reason for o in result.outcomes)
        )

    def test_tally_jc_without_vehicle_stays_check_if_no_tracksheet_jc(self):
        tally = [
            record(
                source="tally",
                job_card="007254",
                vehicle="",
                bill="KL10000126006401",
                amount="698.68",
            )
        ]
        result = compare([], tally)
        self.assertEqual(result.count(ADDED), 0)
        self.assertEqual(result.count(CHECK), 1)
        self.assertIn("no vehicle number", result.outcomes[0].reason)

    def test_a_job_only_in_tally_is_not_added(self):
        tally = [record(source="tally", job_card="006908", vehicle="KL41W2782", bill="HO/SS1690/26-27", on=date(2026, 10, 31))]
        result = compare([], tally)
        self.assertEqual(result.count(ADDED), 0)
        self.assertEqual(result.count(CHECK), 1)

    def test_empty_tally_leaves_tracksheet_rows_out(self):
        track = [record()]
        result = compare(track, [])
        self.assertEqual(result.count(CHECK), 0)
        self.assertEqual(result.uncovered_rows, 1)
        self.assertEqual(result.count(REMOVED), 0)

    def test_job_card_with_no_bill_inside_the_dates_is_left_out(self):
        track = [
            record(
                job_card="006400",
                vehicle="KL07AB1234",
                on=date(2026, 11, 5),
                bill="",
                labour="",
                spares="",
            )
        ]
        other = record(
            source="tally",
            job_card="006401",
            vehicle="KL07AB9999",
            on=date(2026, 11, 6),
            bill="KL10000126007001",
            amount="500",
            voucher_type="Hirise Invoice Service",
        )
        result = compare(track, [other])
        self.assertFalse(any(outcome.job_card == "006400" for outcome in result.outcomes))
        self.assertEqual(result.uncovered_rows, 1)
        self.assertEqual(result.count(CHECK), 1)

    def test_bill_on_a_later_day_inside_the_compare_is_matched(self):
        track = [
            record(
                job_card="006400",
                vehicle="KL07AB1234",
                on=date(2026, 11, 5),
                bill="",
                labour="",
                spares="",
            )
        ]
        bill = record(
            source="tally",
            job_card="006400",
            vehicle="KL07AB1234",
            on=date(2026, 11, 18),
            bill="KL10000126007018",
            amount="1,500",
            voucher_type="Hirise Invoice Service",
            ledgers="CUSTOMER - KL 07AB 1234, SERVICE-GST, LABOUR CHARGE, Output CGST, Output SGST",
            ledamts="1500, 800, 500, 100, 100",
        )
        result = compare(track, [bill])
        row = next(outcome for outcome in result.outcomes if outcome.job_card == "006400")
        self.assertEqual(row.mark, ADDED)
        self.assertEqual(row.track_bill, "7018")
        self.assertIn("05 Nov 2026", row.reason)
        self.assertIn("18 Nov 2026", row.reason)
        self.assertNotIn("Check manually", row.reason)

    def test_duplicate_tracksheet_rows_are_not_changed(self):
        track = [record(row_number=2), record(row_number=3, customer="Basil")]
        tally = [record(source="tally", bill="HO/SS1690/26-27")]
        result = compare(track, tally)
        self.assertEqual(result.count(CHECK), 1)
        self.assertEqual(result.count(ADDED), 0)

    def test_dates_outside_the_tally_file_are_left_unchanged(self):
        track = [record(on=date(2026, 11, 16), job_card="002100", vehicle="KL63L1111")]
        tally = [record(source="tally", on=date(2026, 10, 31), job_card="006908", vehicle="KL41W2782", bill="HO/SS1/26-27")]
        result = compare(track, tally)
        self.assertEqual(result.uncovered_rows, 1)
        self.assertEqual(result.count(REMOVED), 0)
        self.assertEqual(result.count(CHECK), 1)

    def test_service_bill_on_the_same_day_is_included_in_the_fill(self):
        day = date(2026, 11, 13)
        track = [
            record(
                job_card="007362",
                vehicle="KL41R4406",
                customer="SULAIMAN",
                on=day,
                bill="6526",
                labour="3971",
                spares="4275",
                vas="Anti-Rust",
            )
        ]
        hirise = record(
            source="tally",
            job_card="007362",
            vehicle="KL41R4406",
            customer="SULAIMAN",
            on=day,
            bill="KL10000126006526",
            amount="7,524.79",
            voucher_type="Hirise Invoice Service",
            items="O RING DS-5058",
            ledgers=(
                "SULAIMAN - KL 41R 4406, SERVICE-GST, LABOUR CHARGE, Paid Service, "
                "Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, Output-CGST 9%-Labour, Adjust A/C"
            ),
            ledamts="7524.79, 3622.94, 2754, 0, 326.07, 326.07, 247.86, 247.86, -30.01",
        )
        service = record(
            source="tally",
            job_card="",
            vehicle="KL41R4406",
            customer="SULAIMAN",
            on=day,
            bill="HO/SS1819/26-27",
            amount="722",
            voucher_type="SERVICE BILL_GST",
            ledgers="SULAIMAN - KL 41R 4406, ANTI RUST COATING (VAS), DISCOUNT ON LABOUR, CGST, SGST, ROUNDOFF",
            ledamts="722, 680, -68, 55, 55, -0.10",
        )
        result = compare(track, [hirise, service])
        row = next(outcome for outcome in result.outcomes if outcome.job_card == "007362")
        self.assertEqual(row.mark, ADDED)
        self.assertEqual(row.track_bill, "6526")
        self.assertEqual(row.labour, "3,366")
        self.assertEqual(row.spares, "3,622.94")
        self.assertEqual(row.amount, "8,246.79")
        self.assertEqual(row.vas, "Anti-Rust")
        self.assertEqual(row.items, "O RING DS-5058")
        self.assertIn("Nothing is written until you press Write", row.reason)
        self.assertIn("before GST", row.reason)

    def test_tamil_nadu_party_total_is_not_added_to_labour(self):
        day = date(2026, 10, 27)
        track = [
            record(
                job_card="006719",
                vehicle="TN99Q1580",
                customer="KANNAN V",
                on=date(2026, 10, 26),
                bill="",
                labour="",
                spares="",
            )
        ]
        hirise = record(
            source="tally",
            job_card="006719",
            vehicle="TN99Q1580",
            customer="KANNAN",
            on=day,
            bill="KL10000126005973",
            amount="5,340.74",
            voucher_type="Hirise Invoice Service",
            ledgers=(
                "KANNAN-TN 99 Q 1580, SERVICE-GST, LABOUR CHARGE, Paid Service, "
                "Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, Output-CGST 9%-Labour"
            ),
            ledamts="5340.74, 2681.08, 1845, 0, 241.28, 241.28, 166.05, 166.05",
        )
        service = record(
            source="tally",
            job_card="",
            vehicle="TN99Q1580",
            customer="KANNAN",
            on=day,
            bill="HO/SS1636/26-27",
            amount="1444",
            voucher_type="SERVICE BILL -GST",
            ledgers="KANNAN-TN 99 Q 1580, SILENCER COATING (VAS), TEFLON COATING (VAS), CGST, SGST",
            ledamts="1444, 700, 524.40, 109.80, 109.80",
        )
        result = compare(track, [hirise, service])
        row = next(outcome for outcome in result.outcomes if outcome.job_card == "006719")
        self.assertEqual(row.labour, "3,069.40")
        self.assertEqual(row.spares, "2,681.08")
        self.assertEqual(row.amount, "6,784.74")
        self.assertEqual(row.vas, "Silencer Coating, Teflon")
        self.assertNotIn("KANNAN", row.vas)

    def test_service_bills_on_different_days_stay_on_their_own_job(self):
        first = date(2026, 11, 9)
        second = date(2026, 11, 13)
        track = [
            record(job_card="007208", vehicle="KL42V4885", on=first, bill="0389", labour="1", spares="1"),
            record(job_card="007362", vehicle="KL41R4406", on=second, bill="6526", labour="1", spares="1"),
        ]
        bills = [
            record(
                source="tally",
                job_card="007208",
                vehicle="KL42V4885",
                on=first,
                bill="KL10000126006389",
                amount="6449.67",
                voucher_type="Hirise Invoice Service",
                ledgers="SRUTHY - KL 42V 4885, SERVICE-GST, LABOUR CHARGE, Paid Service",
                ledamts="6449.67, 3350.84, 2115, 0",
            ),
            record(
                source="tally",
                job_card="",
                vehicle="KL42V4885",
                on=first,
                bill="HO/SS1780/26-27",
                amount="1180",
                voucher_type="SERVICE BILL_GST",
                ledgers="SRUTHY - KL 42V 4885, AMC(SERVICE) (VAS), CGST, SGST",
                ledamts="1180, 1000, 90, 90",
            ),
            record(
                source="tally",
                job_card="007362",
                vehicle="KL41R4406",
                on=second,
                bill="KL10000126006526",
                amount="7524.79",
                voucher_type="Hirise Invoice Service",
                ledgers="SULAIMAN - KL 41R 4406, SERVICE-GST, LABOUR CHARGE",
                ledamts="7524.79, 3622.94, 2754",
            ),
            record(
                source="tally",
                job_card="",
                vehicle="KL41R4406",
                on=second,
                bill="HO/SS1819/26-27",
                amount="722",
                voucher_type="SERVICE BILL_GST",
                ledgers="SULAIMAN - KL 41R 4406, ANTI RUST COATING (VAS), DISCOUNT ON LABOUR",
                ledamts="722, 680, -68",
            ),
        ]
        result = compare(track, bills)
        sruthy = next(outcome for outcome in result.outcomes if outcome.job_card == "007208")
        sulaiman = next(outcome for outcome in result.outcomes if outcome.job_card == "007362")
        self.assertEqual(sruthy.labour, "3,115")
        self.assertEqual(sruthy.spares, "3,350.84")
        self.assertEqual(sruthy.amount, "7,629.67")
        self.assertEqual(sruthy.vas, "AMC")
        self.assertEqual(sruthy.track_bill, "6389")
        self.assertEqual(sulaiman.labour, "3,366")
        self.assertEqual(sulaiman.vas, "Anti-Rust")
        self.assertNotIn("AMC", sulaiman.vas)

    def test_vehicle_without_a_letter_matches_the_sheet(self):
        track = [
            record(
                job_card="005585",
                vehicle="KL42579",
                customer="REGHU A R",
                on=date(2026, 9, 21),
                bill="",
                labour="",
                spares="",
                status="Received",
            )
        ]
        hirise = record(
            source="tally",
            job_card="005585",
            vehicle="KL42579",
            customer="RAGHU",
            on=date(2026, 9, 25),
            bill="KL10000126005041",
            amount="3,061.55",
            voucher_type="Hirise Invoice Service",
            ledgers=(
                "RAGHU-KL 42 579, SERVICE-GST, LABOUR CHARGE, Paid Service, "
                "Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, Output-CGST 9%-Labour"
            ),
            ledamts="3061.55, 1109.55, 1485.00, 0.00, 99.85, 99.85, 133.65, 133.65",
        )
        result = compare(track, [hirise])
        row = next(outcome for outcome in result.outcomes if outcome.job_card == "005585")
        self.assertEqual(row.mark, ADDED)
        self.assertEqual(row.vehicle, "KL42579")
        self.assertEqual(row.labour, "1,485")
        self.assertEqual(row.spares, "1,109.55")
        self.assertEqual(row.amount, "3,061.55")
        self.assertNotIn("no vehicle", row.reason.lower())

    def test_a_different_number_without_a_letter_stays_apart(self):
        track = [record(job_card="005585", vehicle="KL42579", on=date(2026, 9, 21))]
        hirise = record(
            source="tally",
            job_card="005585",
            vehicle="KL420579",
            on=date(2026, 9, 25),
            bill="KL10000126005041",
            voucher_type="Hirise Invoice Service",
        )
        result = compare(track, [hirise])
        row = result.outcomes[0]
        self.assertEqual(row.mark, CHECK)
        self.assertIn("do not match", row.reason)

    def test_a_sheet_registration_that_is_not_a_vehicle_matches_on_job_card_and_customer(self):
        track = [
            record(
                job_card="004895",
                vehicle="",
                customer="THANKAMANI",
                on=date(2026, 9, 2),
                bill="",
            )
        ]
        hirise = record(
            source="tally",
            job_card="004895",
            vehicle="KL41D5148",
            customer="THANKAMANI",
            on=date(2026, 9, 3),
            bill="KL10000126004300",
            amount="190.98",
            labour="100",
            spares="61.85",
            voucher_type="Hirise Invoice Service",
        )
        result = compare(track, [hirise])
        row = result.outcomes[0]
        self.assertEqual(row.mark, ADDED)
        self.assertEqual(row.vehicle, "KL41D5148")
        self.assertEqual(row.job_card, "004895")
        self.assertIn("branch", row.reason)
        self.assertNotIn("not on the Tracksheet", row.reason)

    def test_the_same_unreadable_registration_is_only_a_suggestion(self):
        bill = record(
            source="tally",
            job_card="004696",
            vehicle="",
            plate_text="KL440P3067",
            customer="NAJEEM",
            on=date(2026, 9, 5),
            bill="KL10000126004381",
            amount="4,197.98",
            voucher_type="Hirise Invoice Service",
        )
        card = record(
            job_card="004696",
            vehicle="",
            plate_text="KL440P3067",
            customer="SHIJA KABEER",
            on=date(2026, 8, 28),
            branch="Aluva",
            sheet_row_id=19094,
        )
        result = compare([], [bill], suggestion_records=[card])
        row = result.outcomes[0]
        self.assertEqual(row.mark, CHECK)
        self.assertEqual(row.suggest_job_card, "004696")
        self.assertEqual(row.suggest_vehicle, "KL440P3067")
        self.assertEqual(row.sheet_row_id, 19094)
        self.assertIn(
            "Possible match: JC 004696, KL440P3067, same registration, 8 days apart.",
            row.reason,
        )
        self.assertNotIn("Added", row.mark)

    def test_a_shared_customer_word_matches_when_the_registration_is_not_a_vehicle(self):
        track = [
            record(
                job_card="004869",
                vehicle="",
                customer="A RADHAKRISHNAN",
                on=date(2026, 9, 2),
            )
        ]
        hirise = record(
            source="tally",
            job_card="004869",
            vehicle="KL40T9852",
            customer="RADHAKRISHNAN",
            on=date(2026, 9, 4),
            bill="KL10000126004322",
            amount="6,001.74",
            labour="2,454.02",
            spares="2,454.02",
            voucher_type="Hirise Invoice Service",
        )
        result = compare(track, [hirise])
        row = result.outcomes[0]
        self.assertEqual(row.mark, ADDED)
        self.assertEqual(row.vehicle, "KL40T9852")
        self.assertIn("branch", row.reason)

    def test_the_same_job_card_at_another_branch_stays_apart(self):
        track = [
            record(
                job_card="004869",
                vehicle="",
                customer="SOMEONE ELSE",
                branch="Angamaly",
                on=date(2026, 9, 2),
            )
        ]
        hirise = record(
            source="tally",
            job_card="004869",
            vehicle="KL40T9852",
            customer="RADHAKRISHNAN",
            branch="Aluva",
            on=date(2026, 9, 4),
            bill="KL10000126004322",
            amount="6,001.74",
            voucher_type="Hirise Invoice Service",
        )
        result = compare(track, [hirise])
        reasons = " ".join(outcome.reason for outcome in result.outcomes)
        self.assertIn("not on the Tracksheet", reasons)
        self.assertNotIn("customer name", reasons)
        voucher = result.vouchers[0]
        self.assertEqual(voucher.status, "No job card")
        self.assertEqual(voucher.job_card_row, "")

    def test_a_blank_tally_vehicle_does_not_take_the_number_without_a_letter(self):
        track = [record(job_card="005585", vehicle="KL42579", on=date(2026, 9, 21))]
        hirise = record(
            source="tally",
            job_card="005585",
            vehicle="",
            on=date(2026, 9, 25),
            bill="KL10000126005041",
            voucher_type="Hirise Invoice Service",
        )
        result = compare(track, [hirise])
        row = next(outcome for outcome in result.outcomes if outcome.job_card == "005585")
        self.assertEqual(row.mark, CHECK)
        self.assertIn("does not show that same number", row.reason)

    def test_a_bill_with_no_amount_is_a_zero_bill(self):
        track = [
            record(
                job_card="007213",
                vehicle="KL41A1234",
                customer="MUHAMMED ASHKHAR N.R",
                on=date(2026, 11, 9),
            )
        ]
        bill = record(
            source="tally",
            job_card="007213",
            vehicle="",
            customer="MUHAMMED ASHKHAR N.R",
            on=date(2026, 11, 9),
            bill="KL10000126Z00591",
            amount="0",
            labour="",
            spares="",
            voucher_type="Hirise Invoice Service",
            items="OTHERS",
        )
        result = compare(track, [bill])
        row = next(outcome for outcome in result.outcomes if "Zero bill" in outcome.reason)
        self.assertEqual(row.mark, CHECK)
        self.assertEqual(row.job_card, "007213")
        self.assertEqual(row.tally_bills, "KL10000126Z00591")
        self.assertEqual(result.count(ADDED), 0)
        self.assertIn("KL10000126Z00591", result.vouchers[0].voucher_number)
        self.assertEqual(result.vouchers[0].status, "Check manually")
        self.assertEqual(result.vouchers[0].job_card_row, "")

    def test_an_explicit_zero_total_is_a_zero_bill(self):
        bill = record(
            source="tally",
            job_card="007218",
            vehicle="KL07AB1234",
            customer="JAYESH K T",
            on=date(2026, 11, 9),
            bill="KL10000126Z00594",
            amount="0",
            labour="0",
            spares="0",
            voucher_type="Hirise Invoice Service",
        )
        result = compare(
            [record(job_card="007218", vehicle="KL07AB1234", on=date(2026, 11, 9))],
            [bill],
        )
        self.assertEqual(result.count(ADDED), 0)
        self.assertIn("Zero bill", result.outcomes[0].reason)

    def test_phone_pay_parts_sale_keeps_its_total(self):
        import xml.etree.ElementTree as ET

        node = ET.fromstring(
            """<BILL>
            <DATE>9-Sep-2026</DATE>
            <VCHNO>HO/P3941/26-27</VCHNO>
            <PARTY>Phone Pay</PARTY>
            <VCHTYPE>SALES-PARTS-GST</VCHTYPE>
            <NARR></NARR>
            <LEDGERS>Phone Pay, GST-SALES-PARTS, SGST, CGST, ROUNDOFF</LEDGERS>
            <LEDAMTS>794.00,672.89,60.56,60.56,0.01</LEDAMTS>
            <ITEMS>CABLE COMP RR BRA 43450K0PD01</ITEMS>
            </BILL>"""
        )
        bill = _record_from_bill(node, 1)
        self.assertEqual(bill.amount, "794")
        self.assertEqual(bill.job_card, "")
        result = compare([], [bill], service_types=["SALES-PARTS-GST"])
        row = result.outcomes[0]
        self.assertNotIn("Zero bill", row.reason)
        self.assertIn("could not be joined", row.reason)
        self.assertEqual(row.amount, "794")
        self.assertEqual(row.mark, CHECK)

    def test_bharat_series_number_matches_when_both_sides_are_the_same(self):
        track = [
            record(
                job_card="005695",
                vehicle="22BH1231B",
                customer="RIJO",
                on=date(2026, 9, 24),
                bill="",
                labour="",
                spares="",
                status="Received",
            )
        ]
        hirise = record(
            source="tally",
            job_card="005695",
            vehicle="22BH1231B",
            customer="RIJO RAJAN",
            on=date(2026, 9, 24),
            bill="KL10000126005039",
            amount="4,413.50",
            voucher_type="Hirise Invoice Service",
            ledgers=(
                "RIJO RAJAN 22BH1231B, SERVICE-GST, LABOUR CHARGE, "
                "Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, Output-CGST 9%-Labour"
            ),
            ledamts="4413.50, 1535.21, 2205.00, 138.18, 138.18, 198.45, 198.45",
        )
        result = compare(track, [hirise])
        row = next(outcome for outcome in result.outcomes if outcome.job_card == "005695")
        self.assertEqual(row.mark, ADDED)
        self.assertEqual(row.vehicle, "22BH1231B")
        self.assertEqual(row.labour, "2,205")
        self.assertEqual(row.spares, "1,535.21")
        self.assertEqual(row.amount, "4,413.50")
        self.assertNotIn("no vehicle", row.reason.lower())

    def test_a_different_bharat_number_stays_apart(self):
        track = [record(job_card="005695", vehicle="22BH1231B", on=date(2026, 9, 24))]
        hirise = record(
            source="tally",
            job_card="005695",
            vehicle="22BH1231A",
            on=date(2026, 9, 24),
            bill="KL10000126005039",
            voucher_type="Hirise Invoice Service",
        )
        result = compare(track, [hirise])
        self.assertEqual(result.outcomes[0].mark, CHECK)
        self.assertIn("do not match", result.outcomes[0].reason)

    def test_service_bill_the_day_after_the_hirise_bill_joins_the_job(self):
        card_on = date(2026, 9, 25)
        hirise_on = date(2026, 9, 28)
        service_on = date(2026, 9, 29)
        track = [
            record(
                job_card="005760",
                vehicle="KL42X2330",
                customer="AMAL",
                on=card_on,
                bill="",
                labour="",
                spares="",
                status="Received",
            )
        ]
        hirise = record(
            source="tally",
            job_card="005760",
            vehicle="KL42X2330",
            customer="AMAL",
            on=hirise_on,
            bill="KL10000126005131",
            amount="300",
            voucher_type="Hirise Invoice Service",
            ledgers="AMAL - KL 42X 2330, SERVICE-GST, LABOUR CHARGE",
            ledamts="300, 200, 100",
        )
        service = record(
            source="tally",
            job_card="",
            vehicle="KL42X2330",
            customer="AMAL",
            on=service_on,
            bill="HO/SS1416/26-27",
            amount="50",
            voucher_type="SERVICE BILL -GST",
            ledgers="AMAL - KL 42X 2330, LABOUR CHARGE, Output CGST, Output SGST",
            ledamts="50, 40, 5, 5",
        )
        result = compare(track, [hirise, service])
        row = next(outcome for outcome in result.outcomes if outcome.job_card == "005760")
        self.assertEqual(row.mark, ADDED)
        self.assertEqual(row.labour, "140")
        self.assertEqual(row.spares, "200")
        self.assertEqual(row.amount, "350")
        self.assertFalse(any("could not be joined" in outcome.reason for outcome in result.outcomes))

    def test_service_bill_between_the_job_card_and_the_hirise_bill_joins(self):
        track = [record(job_card="005760", vehicle="KL42X2330", on=date(2026, 9, 25))]
        hirise = record(
            source="tally",
            job_card="005760",
            vehicle="KL42X2330",
            on=date(2026, 9, 28),
            bill="KL10000126005131",
            amount="300",
            voucher_type="Hirise Invoice Service",
            ledgers="AMAL - KL 42X 2330, SERVICE-GST, LABOUR CHARGE",
            ledamts="300, 200, 100",
        )
        service = record(
            source="tally",
            vehicle="KL42X2330",
            on=date(2026, 9, 27),
            bill="HO/SS1416/26-27",
            amount="50",
            voucher_type="SERVICE BILL -GST",
            ledgers="AMAL - KL 42X 2330, LABOUR CHARGE, Output CGST, Output SGST",
            ledamts="50, 40, 5, 5",
        )
        result = compare(track, [hirise, service])
        row = next(outcome for outcome in result.outcomes if outcome.job_card == "005760")
        self.assertEqual(row.labour, "140")
        self.assertEqual(row.amount, "350")

    def test_service_bill_uses_the_job_card_date_from_the_lookback(self):
        card = record(job_card="005760", vehicle="KL42X2330", on=date(2026, 9, 25))
        hirise = record(
            source="tally",
            job_card="005760",
            vehicle="KL42X2330",
            on=date(2026, 9, 28),
            bill="KL10000126005131",
            amount="300",
            voucher_type="Hirise Invoice Service",
            ledgers="AMAL - KL 42X 2330, SERVICE-GST, LABOUR CHARGE",
            ledamts="300, 200, 100",
        )
        service = record(
            source="tally",
            vehicle="KL42X2330",
            on=date(2026, 9, 29),
            bill="HO/SS1416/26-27",
            amount="50",
            voucher_type="SERVICE BILL -GST",
            ledgers="AMAL - KL 42X 2330, LABOUR CHARGE, Output CGST, Output SGST",
            ledamts="50, 40, 5, 5",
        )
        result = compare([], [hirise, service], suggestion_records=[card])
        row = next(outcome for outcome in result.outcomes if outcome.job_card == "005760")
        self.assertEqual(row.labour, "140")
        self.assertEqual(row.amount, "350")

    def test_service_bill_outside_the_job_window_stays_separate(self):
        track = [record(job_card="005760", vehicle="KL42X2330", on=date(2026, 9, 25))]
        hirise = record(
            source="tally",
            job_card="005760",
            vehicle="KL42X2330",
            on=date(2026, 9, 28),
            bill="KL10000126005131",
            amount="300",
            voucher_type="Hirise Invoice Service",
            ledgers="AMAL - KL 42X 2330, SERVICE-GST, LABOUR CHARGE",
            ledamts="300, 200, 100",
        )

        def service_on(day):
            return record(
                source="tally",
                vehicle="KL42X2330",
                on=day,
                bill="HO/SS1416/26-27",
                amount="50",
                voucher_type="SERVICE BILL -GST",
                ledgers="AMAL - KL 42X 2330, LABOUR CHARGE, Output CGST, Output SGST",
                ledamts="50, 40, 5, 5",
            )

        for day in (date(2026, 9, 24), date(2026, 10, 9)):
            result = compare(track, [hirise, service_on(day)])
            row = next(outcome for outcome in result.outcomes if outcome.job_card == "005760")
            self.assertEqual(row.labour, "100", day)
            self.assertEqual(row.amount, "300", day)
            loose = [outcome for outcome in result.outcomes if "could not be joined" in outcome.reason]
            self.assertEqual(len(loose), 1, day)

    def test_two_jobs_covering_one_service_date_leave_it_out(self):
        track = [
            record(job_card="005760", vehicle="KL42X2330", on=date(2026, 9, 25)),
            record(job_card="005800", vehicle="KL42X2330", on=date(2026, 9, 27), row_number=3),
        ]
        bills = [
            record(
                source="tally",
                job_card="005760",
                vehicle="KL42X2330",
                on=date(2026, 9, 28),
                bill="KL10000126005131",
                amount="300",
                voucher_type="Hirise Invoice Service",
                ledgers="AMAL - KL 42X 2330, SERVICE-GST, LABOUR CHARGE",
                ledamts="300, 200, 100",
            ),
            record(
                source="tally",
                job_card="005800",
                vehicle="KL42X2330",
                on=date(2026, 9, 29),
                bill="KL10000126005180",
                amount="200",
                voucher_type="Hirise Invoice Service",
                ledgers="AMAL - KL 42X 2330, SERVICE-GST, LABOUR CHARGE",
                ledamts="200, 80, 70",
                row_number=4,
            ),
            record(
                source="tally",
                vehicle="KL42X2330",
                on=date(2026, 9, 29),
                bill="HO/SS1416/26-27",
                amount="50",
                voucher_type="SERVICE BILL -GST",
                ledgers="AMAL - KL 42X 2330, LABOUR CHARGE, Output CGST, Output SGST",
                ledamts="50, 40, 5, 5",
            ),
        ]
        result = compare(track, bills)
        by_card = {outcome.job_card: outcome for outcome in result.outcomes}
        self.assertEqual(by_card["005760"].mark, CHECK)
        self.assertEqual(by_card["005800"].mark, CHECK)
        self.assertIn("left out", by_card["005760"].reason)
        self.assertEqual(by_card["005760"].labour, "100")
        self.assertEqual(by_card["005800"].labour, "70")
        self.assertFalse(any("could not be joined" in outcome.reason for outcome in result.outcomes))

    def test_two_hirise_bills_on_one_day_leave_the_service_bill_out(self):
        day = date(2026, 11, 13)
        track = [
            record(job_card="007362", vehicle="KL41R4406", on=day, bill="6526", labour="2754", spares="3622.94"),
            record(job_card="007400", vehicle="KL41R4406", on=day, bill="6600", labour="100", spares="50", row_number=3),
        ]
        bills = [
            record(
                source="tally",
                job_card="007362",
                vehicle="KL41R4406",
                on=day,
                bill="KL10000126006526",
                amount="1000",
                voucher_type="Hirise Invoice Service",
                ledgers="SULAIMAN - KL 41R 4406, SERVICE-GST, LABOUR CHARGE",
                ledamts="1000, 400, 500",
            ),
            record(
                source="tally",
                job_card="007400",
                vehicle="KL41R4406",
                on=day,
                bill="KL10000126006600",
                amount="200",
                voucher_type="Hirise Invoice Service",
                ledgers="SULAIMAN - KL 41R 4406, SERVICE-GST, LABOUR CHARGE",
                ledamts="200, 50, 100",
                row_number=4,
            ),
            record(
                source="tally",
                job_card="",
                vehicle="KL41R4406",
                on=day,
                bill="HO/SS1819/26-27",
                amount="722",
                voucher_type="SERVICE BILL_GST",
                ledgers="SULAIMAN - KL 41R 4406, ANTI RUST COATING (VAS)",
                ledamts="722, 680",
            ),
        ]
        result = compare(track, bills)
        jobs = [outcome for outcome in result.outcomes if outcome.job_card in {"007362", "007400"}]
        self.assertEqual(len(jobs), 2)
        self.assertTrue(all(outcome.mark == CHECK for outcome in jobs))
        self.assertTrue(all("left out" in outcome.reason for outcome in jobs))
        by_card = {outcome.job_card: outcome for outcome in jobs}
        self.assertEqual(by_card["007362"].labour, "500")
        self.assertEqual(by_card["007400"].labour, "100")
        self.assertNotIn("ANTI RUST", by_card["007362"].vas)
        self.assertFalse(any(outcome.job_card == "" and "HO/SS1819" in outcome.reason for outcome in result.outcomes))

    def test_insurance_party_total_includes_accidental_repairs(self):
        day = date(2026, 10, 31)
        track = [
            record(
                job_card="006932",
                vehicle="KL41X6864",
                customer="KUMARAN V P",
                on=date(2026, 10, 14),
                bill="",
                labour="",
                spares="",
            )
        ]
        hirise = record(
            source="tally",
            job_card="006932",
            vehicle="",
            customer="SHIRIRAM GENERAL INSURANCE CO.LTD",
            on=day,
            bill="KL10000126006140",
            amount="27,193.57",
            voucher_type="Hirise Invoice Service",
            ledgers=(
                "SHIRIRAM GENERAL INSURANCE CO.LTD, SERVICE-GST, ACCIDENTAL REPAIRS, "
                "Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, Output-CGST 9%-Labour, Adjust A/C"
            ),
            ledamts="37893.55, 21413.17, 10700, 1927.20, 1927.20, 963, 963, -0.02",
        )
        result = compare(track, [hirise])
        row = result.outcomes[0]
        self.assertEqual(row.vehicle, "KL41X6864")
        self.assertEqual(row.labour, "10,700")
        self.assertEqual(row.spares, "21,413.17")
        self.assertEqual(row.amount, "37,893.55")
        self.assertEqual(row.mark, ADDED)
        self.assertNotIn("not in the ledger list", row.reason)
        self.assertEqual(row.vas, "")
        self.assertEqual(row.track_bill, "6140")

    def test_hyphenated_service_bill_type_is_included(self):
        self.assertTrue(is_service_bill("SERVICE BILL -GST"))
        self.assertTrue(is_service_bill("SERVICE BILL_GST"))
        self.assertFalse(is_service_bill("SERVICE BILL - GST MARAMPILLY"))
        self.assertFalse(is_service_bill("Service GST"))
        self.assertFalse(is_service_bill("RECEIPT  -SERVICE"))
        day = date(2026, 10, 3)
        track = [
            record(
                job_card="005216",
                vehicle="KL07CU4294",
                customer="SILVY VARGHESE",
                on=date(2026, 9, 11),
                bill="5274",
                labour="6,065",
                spares="15,942",
                amount="22,007",
            )
        ]
        hirise = record(
            source="tally",
            job_card="005216",
            vehicle="KL07CU4294",
            customer="SILVY",
            on=day,
            bill="KL10000126005274",
            amount="20,828.10",
            voucher_type="Hirise Invoice Service",
            ledgers="SILVY - KL 07CU 4294, SERVICE-GST, LABOUR CHARGE, Output-SGST 9%, Output-CGST 9%, Output-SGST 9%-Labour, Output-CGST 9%-Labour, Adjust A/C",
            ledamts="20828.10, 13510.93, 4140, 1215.99, 1215.99, 372.60, 372.60, -0.01",
        )
        service = record(
            source="tally",
            vehicle="KL07CU4294",
            customer="SILVY",
            on=day,
            bill="HO/SS1447/26-27",
            amount="1,180.00",
            voucher_type="SERVICE BILL -GST",
            ledgers="SILVY - KL 07CU 4294, AMC(SERVICE) (VAS), CGST, SGST",
            ledamts="1180, 1000, 90, 90",
        )
        result = compare(track, [hirise, service])
        row = result.outcomes[0]
        self.assertEqual(row.labour, "5,140")
        self.assertEqual(row.spares, "13,510.93")
        self.assertEqual(row.amount, "22,008.10")
        self.assertEqual(row.vas, "AMC")
        self.assertEqual(row.mark, ADDED)

    def test_a_saved_extra_voucher_type_joins_as_a_service_bill(self):
        day = date(2026, 10, 3)
        track = [
            record(
                job_card="002232",
                vehicle="KL63L7316",
                customer="ANU MATHEW",
                on=day,
                bill="",
            )
        ]
        hirise = record(
            source="tally",
            job_card="002232",
            vehicle="KL63L7316",
            customer="ANU",
            on=day,
            bill="KL10BB01260002002",
            amount="609.13",
            voucher_type="Hirise Invoice Service",
            ledgers="ANU-KL 63 L 7316, SERVICE-GST, Output CGST, Output SGST",
            ledamts="609.13, 516.21, 46.46, 46.46",
        )
        extra = record(
            source="tally",
            vehicle="KL63L7316",
            customer="ANU",
            on=day,
            bill="AG/L/449/26-27",
            amount="800",
            voucher_type="SERVICE BILL (NEW)",
            ledgers="ANU-KL 63 L 7316, ANTI RUST COTTING, CGST, SGST",
            ledamts="800, 677.97, 61.02, 61.01",
        )
        left_out = compare(track, [hirise, extra])
        alone = next(row for row in left_out.outcomes if row.job_card == "002232")
        self.assertEqual(alone.amount, "609.13")
        joined = compare(track, [hirise, extra], service_types=["SERVICE BILL (NEW)"])
        row = next(item for item in joined.outcomes if item.job_card == "002232")
        self.assertEqual(row.spares, "516.21")
        self.assertEqual(row.labour, "677.97")
        self.assertEqual(row.amount, "1,409.13")
        self.assertEqual(row.mark, ADDED)
        self.assertNotIn("not in the ledger list", row.reason)
        self.assertEqual(row.vas, "")

    def test_cancelled_hirise_bill_is_dropped_and_the_new_bill_is_kept(self):
        text = """<BILLS>
          <BILL>
            <DATE>3-Oct-2026</DATE>
            <VCHNO>KL10000126005274</VCHNO>
            <PARTY>SILVY - KL 07CU 4294</PARTY>
            <NARR>Jobcard No : JC-KL100001-02-2627-005216</NARR>
            <VCHTYPE>Hirise Invoice Service</VCHTYPE>
            <CANCELLED>Yes</CANCELLED>
            <LEDGERS>SILVY - KL 07CU 4294, SERVICE-GST, LABOUR CHARGE</LEDGERS>
            <LEDAMTS>20828.10, 13510.93, 4140</LEDAMTS>
          </BILL>
          <BILL>
            <DATE>3-Oct-2026</DATE>
            <VCHNO>KL10000126005999</VCHNO>
            <PARTY>SILVY - KL 07CU 4294</PARTY>
            <NARR>Jobcard No : JC-KL100001-02-2627-005216</NARR>
            <VCHTYPE>Hirise Invoice Service</VCHTYPE>
            <CANCELLED>No</CANCELLED>
            <LEDGERS>SILVY - KL 07CU 4294, SERVICE-GST, LABOUR CHARGE</LEDGERS>
            <LEDAMTS>15000, 10000, 3000</LEDAMTS>
          </BILL>
          <BILL>
            <DATE>3-Oct-2026</DATE>
            <VCHNO>HO/SS1447/26-27</VCHNO>
            <PARTY>SILVY - KL 07CU 4294</PARTY>
            <VCHTYPE>SERVICE BILL -GST</VCHTYPE>
            <LEDGERS>SILVY - KL 07CU 4294, AMC(SERVICE) (VAS), CGST, SGST</LEDGERS>
            <LEDAMTS>1180, 1000, 90, 90</LEDAMTS>
          </BILL>
          <BILL>
            <DATE>3-Oct-2026</DATE>
            <VCHNO>HO/SS1448/26-27</VCHNO>
            <PARTY>SILVY - KL 07CU 4294</PARTY>
            <VCHTYPE>SERVICE BILL -GST</VCHTYPE>
            <CANCELLED>Yes</CANCELLED>
            <LEDGERS>SILVY - KL 07CU 4294, ANTI RUST COATING (VAS)</LEDGERS>
            <LEDAMTS>722, 680</LEDAMTS>
          </BILL>
        </BILLS>"""
        bills = _vouchers_from_xml(text)
        self.assertEqual([bill.bill for bill in bills], ["KL10000126005999", "HO/SS1447/26-27"])
        track = [
            record(
                job_card="005216",
                vehicle="KL07CU4294",
                customer="SILVY VARGHESE",
                on=date(2026, 9, 11),
                bill="",
                labour="",
                spares="",
            )
        ]
        result = compare(track, bills)
        row = next(outcome for outcome in result.outcomes if outcome.job_card == "005216")
        self.assertEqual(row.track_bill, "5999")
        self.assertEqual(row.labour, "4,000")
        self.assertEqual(row.spares, "10,000")
        self.assertEqual(row.amount, "16,180")
        self.assertEqual(row.vas, "AMC")
        self.assertNotIn("5274", row.track_bill)
        self.assertNotIn("ANTI RUST", row.vas)

    def test_same_job_card_with_a_different_vehicle_names_both_numbers(self):
        track = [
            record(
                job_card="006279",
                vehicle="KL07AW0728",
                customer="ANEEZYA S",
                on=date(2026, 10, 12),
                bill="",
            )
        ]
        tally = [
            record(
                source="tally",
                job_card="006279",
                vehicle="KL04AW0728",
                customer="ANEEZYA S KL04AW0728",
                on=date(2026, 10, 12),
                bill="KL10000126005550",
                amount="2868.11",
                labour="1650",
                spares="780.60",
            )
        ]
        result = compare(track, tally)
        self.assertEqual(result.count(CHECK), 1)
        self.assertEqual(result.count(ADDED), 0)
        self.assertEqual(result.uncovered_rows, 0)
        row = result.outcomes[0]
        self.assertEqual(row.job_card, "006279")
        self.assertEqual(row.vehicle, "KL07AW0728 / KL04AW0728")
        self.assertEqual(row.customer, "ANEEZYA S")
        self.assertEqual(row.track_bill, "")
        self.assertEqual(row.sheet_bill, "")
        self.assertEqual(row.sheet_when, "12 Oct 2026")
        self.assertEqual(row.tally_when, "12 Oct 2026")
        self.assertEqual(row.tally_labour, "1650")
        self.assertEqual(row.tally_spares, "780.60")
        self.assertEqual(row.tally_total, "2,868.11")
        self.assertIn("KL10000126005550", row.tally_bills)
        self.assertIn("KL07AW0728", row.reason)
        voucher = result.vouchers[0]
        self.assertEqual(voucher.status, "Check manually")
        self.assertEqual(voucher.job_card, "006279")
        self.assertEqual(voucher.job_card_row, "006279")
        self.assertEqual(voucher.total, "2,868.11")
        self.assertIn("KL04AW0728", row.reason)
        self.assertIn("vehicle numbers do not match", row.reason)
        self.assertNotIn("not on the Tracksheet", row.reason)


class SampleFileTests(unittest.TestCase):
    def test_sample_invoices_load_as_one_job(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tally.xlsx"
            write_sample(path)
            loaded = load_tally(path)
        self.assertEqual(loaded.skipped, 2)
        self.assertEqual(loaded.records, [])
        self.assertEqual(job_card("HO/SS1690/26-27"), "")

    def test_only_hirise_invoice_service_is_kept(self):
        from openpyxl import Workbook

        from compare.normalize import is_hirise_invoice_service

        self.assertTrue(is_hirise_invoice_service("HiRise Invoice Service"))
        self.assertFalse(is_hirise_invoice_service("AMC"))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tally.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(["Date", "Voucher Type", "Voucher No", "Reference", "Vehicle", "Customer", "Amount", "Branch"])
            sheet.append(["2026-11-10", "HiRise Invoice Service", "KL10000126006116", "6908/26", "KL41W2782", "MATHAI", 1292, "Aluva"])
            sheet.append(["2026-11-10", "Sales Spares GST", "ANG/SP972/26-27", "6908/26", "KL41W2782", "MATHAI", 500, "Aluva"])
            workbook.save(path)
            loaded = load_tally(path)
        self.assertEqual(loaded.skipped, 1)
        self.assertEqual(len(loaded.records), 1)
        self.assertEqual(loaded.records[0].job_card, "006908")
        self.assertEqual(loaded.records[0].voucher_type, "HiRise Invoice Service")


class SuppliedTracksheetTests(unittest.TestCase):
    def test_real_export_has_no_automatic_changes(self):
        track_path = Path(r"C:\Users\admin\Downloads\JobCards_2026-11-16_1127rows.xlsx")
        if not track_path.exists():
            self.skipTest("tracksheet export is not on this machine")
        from compare.load import load_tracksheet

        with tempfile.TemporaryDirectory() as folder:
            tally_path = Path(folder) / "tally.xlsx"
            write_sample(tally_path)
            loaded = load_tally(tally_path)
            result = compare(load_tracksheet(track_path), loaded.records)
        self.assertEqual(loaded.skipped, 2)
        self.assertEqual(result.track_rows, 1127)
        self.assertEqual(result.count(ADDED), 0)
        self.assertEqual(result.count(REMOVED), 0)
        self.assertGreaterEqual(result.count(CHECK), 32)
        self.assertEqual(result.uncovered_rows, 1060)


if __name__ == "__main__":
    unittest.main()
