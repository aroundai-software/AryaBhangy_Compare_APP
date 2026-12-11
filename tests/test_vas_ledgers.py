import json
import tempfile
import unittest
from pathlib import Path

from compare.money import vas_word_for_ledger
from compare.vas_ledgers import VasLedgerStore, fold_ledger_name


class FoldTests(unittest.TestCase):
    def test_capitals_and_spaces_are_the_same_ledger(self):
        self.assertEqual(fold_ledger_name("  CHAIN   LUBE "), fold_ledger_name("chain lube"))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = Path(self.tmp.name) / "vas_ledgers.json"
        self.calls = []
        self.rows = []

    def tearDown(self):
        self.tmp.cleanup()

    def transport(self, method, path, body):
        self.calls.append((method, path, body))
        if method == "GET":
            return 200, list(self.rows)
        if method == "POST" and path == "/vas_ledgers":
            row = {"id": "server-1", "ledger_name": body["ledger_name"], "vas_name": body["vas_name"]}
            self.rows.append(row)
            return 201, [row]
        if method == "POST" and path == "/vas_ledger_changes":
            return 201, [{"id": "hist-1", **body}]
        if method == "PATCH":
            self.rows[0]["vas_name"] = body["vas_name"]
            self.rows[0]["ledger_name"] = body["ledger_name"]
            return 200, list(self.rows)
        if method == "DELETE":
            self.rows.clear()
            return 200, []
        return 500, {"message": "unexpected"}

    def store(self):
        return VasLedgerStore(
            url="https://example.supabase.co",
            key="test-key",
            transport=self.transport,
            cache_file=self.cache,
            computer_name="ALUVA-PC2",
        )

    def test_save_writes_the_ledger_and_a_history_row(self):
        result = self.store().save_ledger("CHAIN LUBRICATION", "Chain Lube")
        self.assertEqual(result["source"], "remote")
        self.assertEqual(result["rows"][0]["ledger_name"], "CHAIN LUBRICATION")
        history = next(call for call in self.calls if call[1] == "/vas_ledger_changes")
        self.assertEqual(history[0], "POST")
        self.assertEqual(history[2]["computer_name"], "ALUVA-PC2")
        self.assertEqual(history[2]["action"], "added")
        self.assertNotIn("date", history[2])
        self.assertEqual(json.loads(self.cache.read_text(encoding="utf-8"))["rows"][0]["id"], "server-1")
        self.assertEqual([call for call in self.calls if call[0] == "GET"], [])

    def test_same_ledger_is_refused(self):
        store = self.store()
        store.save_ledger("CHAIN LUBE", "Chain Lube")
        before = len(self.calls)
        result = store.save_ledger("chain   lube", "Teflon")
        self.assertEqual(len(self.calls), before)
        self.assertEqual(result["note"], "That ledger is already on the list.")
        self.assertEqual(len(self.rows), 1)

    def test_offline_save_stays_on_this_pc(self):
        def down(method, path, body):
            raise __import__("compare.vas_ledgers", fromlist=["LedgerOffline"]).LedgerOffline("down")

        store = VasLedgerStore(
            url="https://example.supabase.co",
            key="test-key",
            transport=down,
            cache_file=self.cache,
            computer_name="ALUVA-PC2",
        )
        result = store.save_ledger("TEFLON COATING", "Teflon")
        self.assertEqual(result["source"], "copy")
        self.assertIn("on this PC", result["note"])
        self.assertEqual(result["rows"][0]["ledger_name"], "TEFLON COATING")

    def test_remove_does_not_download_the_list_first(self):
        store = self.store()
        store.save_ledger("CHAIN LUBE", "Chain Lube")
        self.calls.clear()
        result = store.remove_ledger("server-1", "server-1")
        self.assertEqual([call[0] for call in self.calls], ["DELETE", "POST"])
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["client_id"], "server-1")

    def test_saved_list_is_the_copy_on_this_pc(self):
        store = self.store()
        self.assertIsNone(store.saved_list())
        self.cache.write_text(
            json.dumps(
                {
                    "rows": [
                        {
                            "id": "server-1",
                            "ledger_name": "AMC",
                            "vas_name": "AMC",
                            "updated_at": "2026-12-11T15:30:00",
                        }
                    ],
                    "pending": [],
                    "downloaded_at": "",
                }
            ),
            encoding="utf-8",
        )
        saved = store.saved_list()
        self.assertEqual(len(saved["rows"]), 1)
        self.assertEqual(saved["rows"][0]["ledger_name"], "AMC")
        self.assertEqual(saved["source"], "copy")

    def test_error_list_keeps_the_saved_rows(self):
        """A worker error must keep the PC copy, not wipe the table."""
        self.cache.write_text(
            json.dumps(
                {
                    "rows": [
                        {
                            "id": "server-1",
                            "ledger_name": "AMC",
                            "vas_name": "AMC",
                            "updated_at": "2026-12-11T15:30:00",
                        }
                    ],
                    "pending": [],
                    "downloaded_at": "",
                }
            ),
            encoding="utf-8",
        )
        payload = self.store().error_list("unexpected failure", "local-1")
        self.assertEqual(payload["rows"][0]["ledger_name"], "AMC")
        self.assertEqual(payload["note"], "unexpected failure")
        self.assertEqual(payload["client_id"], "local-1")
        self.assertEqual(payload["source"], "copy")

    def test_program_names_still_map(self):
        self.assertEqual(vas_word_for_ledger("CHAIN LUBRICATION"), "Chain Lube")
