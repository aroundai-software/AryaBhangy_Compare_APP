"""Tally Vouchers table 880 mapping and upsert."""

import unittest
from datetime import date
from unittest.mock import patch

from compare.engine import MATCHED, NO_JOB_CARD, compare
from compare.money import voucher_ledger_lines
from compare.records import Record, VoucherRow
from compare.tally_vouchers import tally_voucher_payload, voucher_upsert_key
from compare import tracksheet_site


def track(**kwargs):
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
        sheet_row_id=4242,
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
        bill="HO/CL/141/26-27",
        amount="8,968",
        voucher_type="Claim Bill-Labour",
        status="",
        service="Claim Bill-Labour",
        adviser="",
        row_number=1,
        narration="Jobcard No : JC-KL100001-02-2627-006932, KL41X6864",
        reference="",
        ledgers="UNITED INDIA, LABOUR CHARGES, Output-SGST 9%, Output-CGST 9%",
        ledamts="8968, 7600, 684, 684",
    )
    values.update(kwargs)
    return Record(**values)


class TallyVoucherMappingTests(unittest.TestCase):
    def test_ledger_lines_keep_amounts_and_drop_noise(self):
        text = voucher_ledger_lines(
            "ARUN - KL 07DK 6784, LABOUR CHARGE, SERVICE-GST, Output-SGST 9%, Output-CGST 9%",
            "609.13, 100, 516.21, 46.46, 46.46",
            party_name="ARUN - KL 07DK 6784",
        )
        self.assertEqual(text, "LABOUR CHARGE | 100")
        self.assertNotIn("SERVICE-GST", text)
        self.assertNotIn("SGST", text)

    def test_payload_uses_baserow_field_names_and_row_id(self):
        row = VoucherRow(
            voucher_number="HO/CL/141/26-27",
            when="14 Oct 2026",
            branch="Aluva",
            voucher_type="Claim Bill-Labour",
            customer="UNITED INDIA",
            registration="KL41X6864",
            job_card="006932",
            job_card_row="006932",
            matched_sheet_row_id=4242,
            labour="7,600",
            spares="",
            total="8,968",
            ledger_lines="LABOUR CHARGES | 7,600",
            items="",
            status=MATCHED,
            note="Claim bill.",
            read_at="14 Dec 2026 16:00",
        )
        payload = tally_voucher_payload(row)
        self.assertEqual(payload["Voucher Number"], "HO/CL/141/26-27")
        self.assertEqual(payload["Party"], "UNITED INDIA")
        self.assertEqual(payload["Job Card Row"], 4242)
        self.assertEqual(payload["Labour"], 7600.0)
        self.assertIsNone(payload["Spares"])
        self.assertEqual(payload["Total"], 8968.0)
        self.assertEqual(payload["Ledger Lines"], "LABOUR CHARGES | 7,600")
        self.assertEqual(voucher_upsert_key(payload), ("HO/CL/141/26-27", "Aluva"))

    def test_payload_skips_blank_voucher_number(self):
        self.assertIsNone(tally_voucher_payload(VoucherRow(voucher_number="")))

    def test_compare_fills_matched_sheet_row_id_and_ledger_lines(self):
        card = track()
        bill = claim()
        result = compare([card], [bill])
        row = result.vouchers[0]
        self.assertEqual(row.status, MATCHED)
        self.assertEqual(row.job_card_row, "006932")
        self.assertEqual(row.matched_sheet_row_id, 4242)
        self.assertIn("LABOUR CHARGES | 7,600", row.ledger_lines)
        self.assertNotIn("Output-SGST", row.ledger_lines)
        payload = tally_voucher_payload(row)
        self.assertEqual(payload["Job Card Row"], 4242)
        self.assertEqual(payload["Labour"], 7600.0)

    def test_unmatched_claim_has_blank_job_card_row_id(self):
        bill = claim(narration="no jc here", bill="CL-NONE")
        result = compare([], [bill])
        row = result.vouchers[0]
        self.assertEqual(row.status, NO_JOB_CARD)
        self.assertEqual(row.matched_sheet_row_id, 0)
        self.assertEqual(tally_voucher_payload(row)["Job Card Row"], "")

    def test_claim_parts_payload_puts_spares(self):
        card = track(sheet_row_id=99)
        bill = claim(
            bill="HO/CP/148/26-27",
            voucher_type="Claim Bill-Parts",
            service="Claim Bill-Parts",
            amount="12,253",
            customer="UNIVERSAL SOMPO",
            ledgers=(
                "UNIVERSAL SOMPO, GST-SALES-PARTS, Output-SGST 9%, Output-CGST 9%"
            ),
            ledamts="12253, 10383.87, 934.565, 934.565",
            narration="KL41X6864",
        )
        result = compare([card], [bill])
        row = result.vouchers[0]
        self.assertEqual(row.spares, "10,383.87")
        self.assertEqual(row.labour, "")
        payload = tally_voucher_payload(row)
        self.assertEqual(payload["Spares"], 10383.87)
        self.assertIsNone(payload["Labour"])
        self.assertEqual(payload["Job Card Row"], 99)


class TallyVoucherUpsertTests(unittest.TestCase):
    def test_demo_upsert_is_idempotent_by_number_and_branch(self):
        payloads = [
            {
                "Voucher Number": "V1",
                "Branch": "Aluva",
                "Labour": 100.0,
                "Spares": None,
                "Total": 118.0,
                "Voucher Type": "Claim Bill-Labour",
                "Party": "INS",
                "Date": "1 Nov 2026",
                "Registration": "",
                "JC Number": "",
                "Job Card Row": "",
                "Ledger Lines": "LABOUR CHARGES | 100",
                "Item Lines": "",
                "Status": MATCHED,
                "Note": "",
                "Read At": "",
            }
        ]
        store = {}

        class _Response:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return b'{"updated": 1, "results": []}'

        with patch.object(tracksheet_site, "_demo_voucher_store", store):
            with patch.object(tracksheet_site, "SITE", "https://demo.example.com"):
                with patch.object(tracksheet_site, "DATABASE", "https://demo.example.com"):
                    with patch.object(tracksheet_site, "_demo_confirmed", True):
                        with patch(
                            "compare.tracksheet_site.urllib.request.urlopen",
                            return_value=_Response(),
                        ) as opened:
                            first = tracksheet_site.write_tally_vouchers(payloads)
                            payloads[0]["Labour"] = 200.0
                            second = tracksheet_site.write_tally_vouchers(payloads)
        self.assertEqual(first["updated"], 1)
        self.assertEqual(second["updated"], 1)
        self.assertEqual(len(store), 1)
        self.assertEqual(store[("V1", "Aluva")]["Labour"], 200.0)
        request = opened.call_args.args[0]
        self.assertEqual(
            request.get_header("Authorization"),
            "Token " + tracksheet_site.DEMO_TOKEN,
        )
        self.assertIn("/api/local/vouchers", request.full_url)

    def test_demo_voucher_write_fails_when_the_site_does_not_answer(self):
        payloads = [
            {
                "Voucher Number": "V2",
                "Branch": "Aluva",
                "Labour": 1.0,
                "Status": MATCHED,
            }
        ]
        with patch.object(tracksheet_site, "SITE", "https://demo.example.com"):
            with patch.object(tracksheet_site, "DATABASE", "https://demo.example.com"):
                with patch.object(tracksheet_site, "_demo_confirmed", True):
                    with patch(
                        "compare.tracksheet_site.urllib.request.urlopen",
                        side_effect=OSError("refused"),
                    ):
                        with self.assertRaises(tracksheet_site.SiteError) as caught:
                            tracksheet_site.write_tally_vouchers(payloads)
        self.assertIn("voucher", str(caught.exception).lower())


if __name__ == "__main__":
    unittest.main()
