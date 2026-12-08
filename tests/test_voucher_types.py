import unittest
from unittest.mock import patch

from compare.tally_gateway import (
    resolve_voucher_type_names,
    voucher_type_alias_map,
    voucher_types_from_xml,
)


SAMPLE = """<ENVELOPE><BODY><DATA><COLLECTION>
 <VOUCHERTYPE NAME="Hirise Invoice Service" RESERVEDNAME="">
  <LANGUAGENAME.LIST><NAME.LIST TYPE="String">
   <NAME>Hirise Invoice Service</NAME>
  </NAME.LIST></LANGUAGENAME.LIST>
 </VOUCHERTYPE>
 <VOUCHERTYPE NAME="SERVICE BILL ( NEW)" RESERVEDNAME="">
  <LANGUAGENAME.LIST><NAME.LIST TYPE="String">
   <NAME>SERVICE BILL (NEW)</NAME>
  </NAME.LIST></LANGUAGENAME.LIST>
 </VOUCHERTYPE>
 <VOUCHERTYPE NAME="Receipt" RESERVEDNAME="">
  <LANGUAGENAME.LIST><NAME.LIST TYPE="String">
   <NAME>RECEIPT</NAME>
  </NAME.LIST></LANGUAGENAME.LIST>
 </VOUCHERTYPE>
 <VOUCHERTYPE NAME="Branch Transfer Out" RESERVEDNAME="">
  <LANGUAGENAME.LIST><NAME.LIST TYPE="String">
   <NAME>Branch Transfer Out</NAME>
   <NAME>Sales Stock Transfer -GST</NAME>
  </NAME.LIST></LANGUAGENAME.LIST>
 </VOUCHERTYPE>
 <VOUCHERTYPE NAME="SERVICE BILL -GST" RESERVEDNAME="">
  <LANGUAGENAME.LIST><NAME.LIST TYPE="String">
   <NAME>SERVICE BILL -GST</NAME>
  </NAME.LIST></LANGUAGENAME.LIST>
 </VOUCHERTYPE>
</COLLECTION></DATA></BODY></ENVELOPE>"""


class VoucherTypeNameTests(unittest.TestCase):
    def test_the_bill_name_is_one_row_and_the_alias_is_not(self):
        masters = voucher_types_from_xml(SAMPLE)
        names = [bill for bill, _spellings in masters]
        self.assertEqual(
            names,
            [
                "Hirise Invoice Service",
                "SERVICE BILL ( NEW)",
                "Receipt",
                "Branch Transfer Out",
                "SERVICE BILL -GST",
            ],
        )
        self.assertNotIn("SERVICE BILL (NEW)", names)
        aliases = voucher_type_alias_map(masters)
        self.assertEqual(aliases["SERVICE BILL (NEW)"], "SERVICE BILL ( NEW)")
        self.assertEqual(aliases["RECEIPT"], "Receipt")
        self.assertEqual(aliases["Sales Stock Transfer -GST"], "Branch Transfer Out")
        self.assertNotIn("Hirise Invoice Service", aliases)
        self.assertNotIn("SERVICE BILL -GST", aliases)

    def _resolve(self, chosen, xml=SAMPLE):
        masters = voucher_types_from_xml(xml)
        with patch("compare.tally_gateway._voucher_type_catalog", return_value=masters):
            return resolve_voucher_type_names(chosen)

    def test_a_saved_alias_requests_every_spelling_of_that_type(self):
        self.assertEqual(
            self._resolve(["Hirise Invoice Service", "SERVICE BILL (NEW)", "SERVICE BILL -GST"]),
            [
                "Hirise Invoice Service",
                "SERVICE BILL (NEW)",
                "SERVICE BILL ( NEW)",
                "SERVICE BILL -GST",
            ],
        )
        self.assertEqual(
            self._resolve(["SERVICE BILL ( NEW)", "SERVICE BILL (NEW)"]),
            ["SERVICE BILL ( NEW)", "SERVICE BILL (NEW)"],
        )
        self.assertEqual(self._resolve(["SALES-PARTS-GST"]), ["SALES-PARTS-GST"])

    def test_a_renamed_spacing_still_requests_the_saved_name_and_the_current_name(self):
        xml = """<ENVELOPE><BODY><DATA><COLLECTION>
         <VOUCHERTYPE NAME="SERVICE BILL (NEW)" RESERVEDNAME="">
          <LANGUAGENAME.LIST><NAME.LIST TYPE="String">
           <NAME>SERVICE BILL (NEW)</NAME>
          </NAME.LIST></LANGUAGENAME.LIST>
         </VOUCHERTYPE>
        </COLLECTION></DATA></BODY></ENVELOPE>"""
        self.assertEqual(
            self._resolve(["Hirise Invoice Service", "SERVICE BILL ( NEW)"], xml),
            ["Hirise Invoice Service", "SERVICE BILL ( NEW)", "SERVICE BILL (NEW)"],
        )

    def test_two_types_that_differ_by_a_space_stay_separate(self):
        xml = """<ENVELOPE><BODY><DATA><COLLECTION>
         <VOUCHERTYPE NAME="AB" RESERVEDNAME=""><LANGUAGENAME.LIST><NAME.LIST TYPE="String">
          <NAME>AB</NAME>
         </NAME.LIST></LANGUAGENAME.LIST></VOUCHERTYPE>
         <VOUCHERTYPE NAME="A B" RESERVEDNAME=""><LANGUAGENAME.LIST><NAME.LIST TYPE="String">
          <NAME>A B</NAME>
         </NAME.LIST></LANGUAGENAME.LIST></VOUCHERTYPE>
        </COLLECTION></DATA></BODY></ENVELOPE>"""
        self.assertEqual(self._resolve(["AB"], xml), ["AB"])
        self.assertEqual(self._resolve(["A B"], xml), ["A B"])

    def test_an_alias_that_names_another_type_does_not_pull_that_type(self):
        xml = """<ENVELOPE><BODY><DATA><COLLECTION>
         <VOUCHERTYPE NAME="Branch Transfer Out" RESERVEDNAME="">
          <LANGUAGENAME.LIST><NAME.LIST TYPE="String">
           <NAME>Branch Transfer Out</NAME>
           <NAME>Sales Stock Transfer -GST</NAME>
          </NAME.LIST></LANGUAGENAME.LIST>
         </VOUCHERTYPE>
         <VOUCHERTYPE NAME="Sales Stock Transfer -GST" RESERVEDNAME="">
          <LANGUAGENAME.LIST><NAME.LIST TYPE="String">
           <NAME>Sales Stock Transfer -GST</NAME>
          </NAME.LIST></LANGUAGENAME.LIST>
         </VOUCHERTYPE>
        </COLLECTION></DATA></BODY></ENVELOPE>"""
        self.assertEqual(self._resolve(["Branch Transfer Out"], xml), ["Branch Transfer Out"])
        self.assertEqual(
            self._resolve(["Sales Stock Transfer -GST"], xml),
            ["Sales Stock Transfer -GST"],
        )

    def test_resolve_keeps_the_saved_name_when_tally_does_not_answer(self):
        saved = ["SERVICE BILL (NEW)", "Hirise Invoice Service"]
        with unittest.mock.patch(
            "compare.tally_gateway._voucher_type_catalog",
            side_effect=OSError("refused"),
        ):
            self.assertEqual(resolve_voucher_type_names(saved), saved)
