import unittest

from compare.session import ALL_BRANCHES, _linked_branch, branch_guard
from compare.worker import Worker

ALUVA = "Arya Bhangy Motors, Aluva - (2025-2026)"
ANGA = "Arya Bhangy Motors,Angamally Branch - (2025-2026)"
LINKS = {ALUVA: "Aluva", ANGA: "Angamaly"}
BRANCHES = [ALL_BRANCHES, "Aluva", "Angamaly", "Bigwing Aluva"]


class LinkedBranchTests(unittest.TestCase):
    def test_exact_name_finds_the_link(self):
        self.assertEqual(_linked_branch(ALUVA, LINKS), "Aluva")

    def test_name_is_matched_ignoring_case_and_spaces(self):
        self.assertEqual(_linked_branch("  " + ANGA.upper() + " ", LINKS), "Angamaly")

    def test_unknown_or_blank_company_has_no_link(self):
        self.assertEqual(_linked_branch("Some other company", LINKS), "")
        self.assertEqual(_linked_branch("", LINKS), "")
        self.assertEqual(_linked_branch(ALUVA, None), "")


class BranchGuardTests(unittest.TestCase):
    def test_linked_company_and_same_branch_continues(self):
        self.assertEqual(branch_guard("Aluva", ALUVA, BRANCHES, LINKS), ("", "Aluva"))

    def test_all_branches_uses_the_linked_branch(self):
        self.assertEqual(
            branch_guard(ALL_BRANCHES, ANGA, BRANCHES, LINKS), ("", "Angamaly")
        )

    def test_other_branch_than_the_link_is_refused(self):
        message, branch = branch_guard("Angamaly", ALUVA, BRANCHES, LINKS)
        self.assertEqual(branch, "")
        self.assertIn("differ", message)
        self.assertIn("Linked branch : Aluva", message)

    def test_company_without_a_link_is_refused(self):
        message, branch = branch_guard("Aluva", ALUVA, BRANCHES, {})
        self.assertEqual(branch, "")
        self.assertIn("not linked", message)

    def test_no_open_company_is_refused(self):
        message, branch = branch_guard("Aluva", "", BRANCHES, LINKS)
        self.assertEqual(branch, "")
        self.assertIn("not linked", message)


class WorkerLinkStoreTests(unittest.TestCase):
    def test_links_are_cleaned_and_all_branches_is_dropped(self):
        worker = Worker(stdin=iter(()), stdout=None)
        worker._store_company_branch_links(
            {
                "company_branch_by_company": {
                    " Co A ": " Aluva ",
                    "Co B": ALL_BRANCHES,
                    "": "Aluva",
                    "Co C": "",
                }
            }
        )
        self.assertEqual(worker._company_branch_links, {"Co A": "Aluva"})

    def test_missing_field_keeps_the_saved_links(self):
        worker = Worker(stdin=iter(()), stdout=None)
        worker._company_branch_links = {"Co A": "Aluva"}
        worker._store_company_branch_links({})
        self.assertEqual(worker._company_branch_links, {"Co A": "Aluva"})

    def test_an_empty_map_clears_the_links(self):
        worker = Worker(stdin=iter(()), stdout=None)
        worker._company_branch_links = {"Co A": "Aluva"}
        worker._store_company_branch_links({"company_branch_by_company": {}})
        self.assertEqual(worker._company_branch_links, {})


if __name__ == "__main__":
    unittest.main()
