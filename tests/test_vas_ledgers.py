import json
import tempfile
import unittest
from pathlib import Path

from compare.money import use_vas_ledgers, vas_word_for_ledger
from unittest import mock

from compare.vas_ledgers import (
    DEFAULT_VAS_LEDGERS,
    LedgerOffline,
    VasLedgerStore,
    _india_tz,
    _now_stamp,
    fold_ledger_name,
)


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
        use_vas_ledgers(None)

    def transport(self, method, path, body):
        self.calls.append((method, path, body))
        if method == "GET":
            return 200, list(self.rows)
        if method == "POST" and path == "/vas_ledgers":
            folded = fold_ledger_name(body["ledger_name"])
            for row in self.rows:
                if fold_ledger_name(row.get("ledger_name")) == folded:
                    return 409, {"message": "duplicate"}
            row = {
                "id": f"server-{len(self.rows) + 1}",
                "ledger_name": body["ledger_name"],
                "vas_name": body["vas_name"],
                "updated_at": "2026-12-12T10:00:00",
            }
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
        result = self.store().save_ledger("CHAIN LUBRICATION (VAS)", "Chain Lube")
        self.assertEqual(result["source"], "remote")
        self.assertEqual(result["rows"][0]["ledger_name"], "CHAIN LUBRICATION (VAS)")
        history = next(call for call in self.calls if call[1] == "/vas_ledger_changes")
        self.assertEqual(history[0], "POST")
        self.assertEqual(history[2]["computer_name"], "ALUVA-PC2")
        self.assertEqual(history[2]["action"], "added")
        self.assertNotIn("date", history[2])
        cached = json.loads(self.cache.read_text(encoding="utf-8"))
        self.assertEqual(cached["rows"][0]["id"], "server-1")
        self.assertTrue(cached["downloaded_at"])
        self.assertEqual([call for call in self.calls if call[0] == "GET"], [])

    def test_history_failure_does_not_requeue_a_saved_ledger(self):
        def transport(method, path, body):
            self.calls.append((method, path, body))
            if method == "POST" and path == "/vas_ledgers":
                row = {
                    "id": "server-1",
                    "ledger_name": body["ledger_name"],
                    "vas_name": body["vas_name"],
                    "updated_at": "2026-12-12T10:00:00",
                }
                self.rows.append(row)
                return 201, [row]
            if method == "POST" and path == "/vas_ledger_changes":
                raise LedgerOffline("history down")
            return 500, {"message": "unexpected"}

        store = VasLedgerStore(
            url="https://example.supabase.co",
            key="test-key",
            transport=transport,
            cache_file=self.cache,
            computer_name="ALUVA-PC2",
        )
        result = store.save_ledger("AMC", "AMC")
        self.assertEqual(result["source"], "remote")
        self.assertEqual(result["rows"][0]["ledger_name"], "AMC")
        cached = json.loads(self.cache.read_text(encoding="utf-8"))
        self.assertEqual(cached["pending"], [])
        self.assertEqual(cached["rows"][0]["id"], "server-1")
        self.assertEqual(len(self.rows), 1)

    def test_same_ledger_is_refused(self):
        store = self.store()
        store.save_ledger("CHAIN LUBRICATION (VAS)", "Chain Lube")
        before = len(self.calls)
        result = store.save_ledger("chain   lubrication (vas)", "Teflon")
        self.assertEqual(len(self.calls), before)
        self.assertEqual(result["note"], "That ledger is already on the list.")
        self.assertEqual(len(self.rows), 1)

    def test_offline_save_stays_on_this_pc(self):
        def down(method, path, body):
            raise LedgerOffline("down")

        store = VasLedgerStore(
            url="https://example.supabase.co",
            key="test-key",
            transport=down,
            cache_file=self.cache,
            computer_name="ALUVA-PC2",
        )
        result = store.save_ledger("TEFLON COATING (VAS)", "Teflon")
        self.assertEqual(result["source"], "copy")
        self.assertIn("saved here for now", result["note"])
        self.assertEqual(result["rows"][0]["ledger_name"], "TEFLON COATING (VAS)")
        self.assertTrue(result["rows"][0]["updated_at"])
        cached = json.loads(self.cache.read_text(encoding="utf-8"))
        self.assertTrue(cached["pending"][0].get("updated_at"))

    def test_flush_writes_pending_rows_into_the_pc_copy(self):
        def down(method, path, body):
            raise LedgerOffline("down")

        offline = VasLedgerStore(
            url="https://example.supabase.co",
            key="test-key",
            transport=down,
            cache_file=self.cache,
            computer_name="ALUVA-PC2",
        )
        offline.save_ledger("AMC", "AMC")
        offline.save_ledger("CHAIN LUBRICATION (VAS)", "Chain Lube")
        cached = json.loads(self.cache.read_text(encoding="utf-8"))
        self.assertEqual(len(cached["pending"]), 2)
        self.assertEqual(cached["rows"], [])

        result = self.store().save_ledger("TEFLON COATING (VAS)", "Teflon")
        self.assertEqual(result["source"], "remote")
        cached = json.loads(self.cache.read_text(encoding="utf-8"))
        self.assertEqual(cached["pending"], [])
        names = {row["ledger_name"] for row in cached["rows"]}
        self.assertEqual(names, {"AMC", "CHAIN LUBRICATION (VAS)", "TEFLON COATING (VAS)"})
        self.assertEqual({row["id"] for row in cached["rows"]}, {"server-1", "server-2", "server-3"})

    def test_duplicate_pending_add_is_dropped_on_flush(self):
        def down(method, path, body):
            raise LedgerOffline("down")

        offline = VasLedgerStore(
            url="https://example.supabase.co",
            key="test-key",
            transport=down,
            cache_file=self.cache,
            computer_name="ALUVA-PC2",
        )
        offline.save_ledger("AMC", "AMC")
        offline.save_ledger("TEFLON COATING (VAS)", "Teflon")
        # Another PC already saved AMC on the shared list.
        self.rows = [
            {
                "id": "server-amc",
                "ledger_name": "AMC",
                "vas_name": "AMC",
                "updated_at": "2026-12-12T09:00:00",
            }
        ]
        result = self.store().list_ledgers()
        self.assertEqual(result["source"], "remote")
        self.assertEqual(result["note"], "")
        names = [row["ledger_name"] for row in result["rows"]]
        self.assertEqual(names.count("AMC"), 1)
        self.assertIn("TEFLON COATING (VAS)", names)
        cached = json.loads(self.cache.read_text(encoding="utf-8"))
        self.assertEqual(cached["pending"], [])
        self.assertEqual(names.count("AMC"), 1)

    def test_remove_does_not_download_the_list_first(self):
        store = self.store()
        store.save_ledger("CHAIN LUBRICATION (VAS)", "Chain Lube")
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

    def test_seed_defaults_still_map(self):
        use_vas_ledgers(DEFAULT_VAS_LEDGERS)
        self.assertEqual(vas_word_for_ledger("CHAIN LUBRICATION (VAS)"), "Chain Lube")

    def test_empty_shared_list_is_seeded_with_history(self):
        store = self.store()
        self.assertEqual(self.rows, [])
        result = store.ensure_seeded()
        self.assertEqual(result["source"], "remote")
        self.assertEqual(len(self.rows), len(DEFAULT_VAS_LEDGERS))
        history = [call for call in self.calls if call[1] == "/vas_ledger_changes"]
        self.assertEqual(len(history), len(DEFAULT_VAS_LEDGERS))
        self.assertTrue(all(call[2]["action"] == "added" for call in history))
        self.assertEqual(vas_word_for_ledger("CHAIN LUBRICATION (VAS)"), "Chain Lube")
        self.assertIn("Chain Lube", result["words"])

    def test_seed_skips_when_shared_list_has_rows(self):
        self.rows = [
            {
                "id": "server-1",
                "ledger_name": "CUSTOM LEDGER",
                "vas_name": "Custom",
                "updated_at": "2026-12-12T10:00:00",
            }
        ]
        result = self.store().ensure_seeded()
        self.assertEqual(len(self.rows), 1)
        self.assertEqual(result["rows"][0]["ledger_name"], "CUSTOM LEDGER")
        self.assertEqual(vas_word_for_ledger("CUSTOM LEDGER"), "Custom")
        self.assertIsNone(vas_word_for_ledger("CHAIN LUBRICATION (VAS)"))
        history = [call for call in self.calls if call[1] == "/vas_ledger_changes"]
        self.assertEqual(history, [])


class IndiaStampTests(unittest.TestCase):
    def test_now_stamp_returns_an_iso_datetime(self):
        stamp = _now_stamp()
        self.assertRegex(stamp, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")

    def test_india_tz_falls_back_when_zoneinfo_is_missing(self):
        with mock.patch(
            "compare.vas_ledgers.ZoneInfo",
            side_effect=Exception("No time zone found with key Asia/Kolkata"),
        ):
            tz = _india_tz()
            stamp = _now_stamp()
        self.assertEqual(getattr(tz, "tzname", lambda _dt: None)(None), "IST")
        self.assertRegex(stamp, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")
