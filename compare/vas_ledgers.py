"""Shared VAS ledger list.

Compare maps bills from this list. The PC keeps a copy. An empty shared table
is filled once from DEFAULT_VAS_LEDGERS, with a history row for each insert.
"""

from __future__ import annotations

import json
import os
import re
import socket
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

_TIMEOUT = 5
# Fixed IST when the IANA DB is missing (Windows embeddable Python without tzdata).
_INDIA_OFFSET = timezone(timedelta(hours=5, minutes=30), name="IST")

# First fill for an empty shared table. Later edits stay in Supabase.
# Client list 14 Dec 2026 (VAS LEDGERS.xlsx). EXPRESS SERVICE is added by hand.
DEFAULT_VAS_LEDGERS = (
    ("AMC(SERVICE) (VAS)", "AMC"),
    ("TEFLON COATING (VAS)", "Teflon"),
    ("TEFLON COATING (VAS) - RG", "Teflon (Outside)"),
    ("BOTTOM PAINTING (VAS)", "Bottom Painting"),
    ("DECARBONISING (VAS)", "Decarbonising"),
    ("CHAIN LUBRICATION (VAS)", "Chain Lube"),
    ("ARM GREASING (VAS)", "Pivot Arm Greasing"),
    ("FULL PAINTING (VAS)", "Full Painting"),
    ("INJECTOR CLEANING (VAS)", "Injector Cleaning"),
    ("ANTI RUST COATING (VAS)", "Anti-Rust"),
    ("ANTI RUST COATING (VAS) -RG", "Anti-Rust (Outside)"),
    ("FORK REPAIR (VAS)", "Fork Oil Change"),
    ("CARBURETOR-OVERHAUL (VAS)", "Carburetor Overhaul"),
    ("SILENCER COATING (VAS)", "Silencer Coating"),
    ("BATTERY CHANGE (VAS)", "Battery"),
    ("TYRE FITTING (VAS)", "Tyre"),
    ("QUICK DC SERVICE (VAS)", "Quick DC"),
    ("EXTENDED WARRANTY PLUS(VAS)", "EW+"),
)


class LedgerRejected(Exception):
    """The shared list refused this save."""


class LedgerOffline(Exception):
    """The shared list could not be reached."""


def vas_words(rows=None) -> list[str]:
    """Tracksheet VAS words from the shared rows, or from the seed defaults."""
    words = []
    source = rows if rows is not None else (
        {"vas_name": word} for _ledger, word in DEFAULT_VAS_LEDGERS
    )
    for row in source:
        if isinstance(row, dict):
            word = str(row.get("vas_name") or "").strip()
        else:
            word = str(row[1] if len(row) > 1 else row[0] or "").strip()
        if word and word not in words:
            words.append(word)
    return words


def apply_rows_to_compare(rows) -> None:
    """Point Compare at these shared rows for this process."""
    from compare.money import use_vas_ledgers

    use_vas_ledgers(rows or [])


def fold_ledger_name(name) -> str:
    """Capitals and extra spaces are the same ledger."""
    return re.sub(r"\s+", " ", str(name or "").strip()).lower()


def display_ledger_name(name) -> str:
    return re.sub(r"\s+", " ", str(name or "").strip())


def _india_tz():
    """Asia/Kolkata when tzdata is present; otherwise a fixed +05:30 offset."""
    try:
        return ZoneInfo("Asia/Kolkata")
    except Exception:
        return _INDIA_OFFSET


def _now_stamp() -> str:
    """India time, used when the save reply has no clock time of its own."""
    return datetime.now(_india_tz()).replace(microsecond=0).isoformat()


def load_supabase_env(root=None) -> None:
    """Read the project .env without replacing values already in the environment."""
    path = Path(root or os.getcwd()) / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        key = key.strip()
        if key not in {"SUPABASE_URL", "SUPABASE_ANON_KEY"}:
            continue
        value = value.strip().strip('"').strip("'")
        if value and not os.environ.get(key):
            os.environ[key] = value


def cache_path() -> Path:
    appdata = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA") or ""
    folder = Path(appdata) / "AryabhangyCompare" if appdata else Path.cwd()
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "vas_ledgers.json"


def _empty_cache() -> dict:
    return {"rows": [], "pending": [], "downloaded_at": ""}


def read_cache(path=None) -> dict:
    file = Path(path) if path else cache_path()
    if not file.is_file():
        return _empty_cache()
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _empty_cache()
    if not isinstance(data, dict):
        return _empty_cache()
    rows = data.get("rows") if isinstance(data.get("rows"), list) else []
    pending = data.get("pending") if isinstance(data.get("pending"), list) else []
    return {
        "rows": rows,
        "pending": pending,
        "downloaded_at": str(data.get("downloaded_at") or ""),
    }


def write_cache(data, path=None) -> None:
    file = Path(path) if path else cache_path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _mark_downloaded(cached) -> None:
    """Record when this PC last got a fresh shared list (or a confirmed save)."""
    cached["downloaded_at"] = _now_stamp()


def _apply_pending(rows, pending) -> list:
    shown = [dict(row) for row in rows if isinstance(row, dict)]
    for item in pending:
        if not isinstance(item, dict):
            continue
        op = item.get("op")
        stamp = str(item.get("updated_at") or "") or _now_stamp()
        if op == "added":
            shown.append(
                {
                    "id": item.get("local_id") or "",
                    "ledger_name": item.get("ledger_name") or "",
                    "vas_name": item.get("vas_name") or "",
                    "updated_at": stamp,
                }
            )
        elif op == "updated":
            target = item.get("id") or ""
            for row in shown:
                if row.get("id") == target:
                    row["ledger_name"] = item.get("ledger_name") or row.get("ledger_name")
                    row["vas_name"] = item.get("vas_name") or row.get("vas_name")
                    row["updated_at"] = stamp
        elif op == "removed":
            target = item.get("id") or ""
            shown = [row for row in shown if row.get("id") != target]
    shown.sort(key=lambda row: fold_ledger_name(row.get("ledger_name")))
    return shown


class VasLedgerStore:
    def __init__(self, root=None, url=None, key=None, transport=None, cache_file=None, computer_name=None):
        load_supabase_env(root)
        self.url = (url if url is not None else os.environ.get("SUPABASE_URL") or "").rstrip("/")
        self.key = key if key is not None else (os.environ.get("SUPABASE_ANON_KEY") or "")
        self.transport = transport
        self.cache_file = cache_file
        self.computer_name = (computer_name or socket.gethostname() or "This PC").strip() or "This PC"

    def saved_list(self) -> dict | None:
        """The copy already on this PC, or None when this PC has never saved one."""
        file = Path(self.cache_file) if self.cache_file else cache_path()
        if not file.is_file():
            return None
        cached = read_cache(file)
        shown = _apply_pending(cached["rows"], cached["pending"])
        note = ""
        if cached["pending"]:
            note = "Some changes are still only here. They will go to every branch when the connection is back."
        return self._payload(shown, "copy", note)

    def error_list(self, note, client_id="") -> dict:
        """Keep the saved copy after an unexpected failure. Never wipe the table."""
        message = str(note or "").strip() or "The shared list could not be reached."
        payload = self.saved_list()
        if payload is None:
            payload = self._payload([], "copy", message)
        else:
            payload = dict(payload)
            payload["note"] = message
        marker = str(client_id or "").strip()
        if marker:
            payload["client_id"] = marker
        return payload

    def list_ledgers(self) -> dict:
        if not self.url or not self.key:
            cached = read_cache(self.cache_file)
            shown = _apply_pending(cached["rows"], cached["pending"])
            apply_rows_to_compare(shown)
            return self._payload(
                shown,
                "copy",
                "The shared list is not connected here.",
            )
        self._flush_pending()
        cached = read_cache(self.cache_file)
        try:
            rows = self._get_rows()
        except LedgerOffline:
            shown = _apply_pending(cached["rows"], cached["pending"])
            apply_rows_to_compare(shown)
            return self._payload(
                shown,
                "copy",
                "Showing the last downloaded list. The shared list could not be reached.",
            )
        cached["rows"] = rows
        _mark_downloaded(cached)
        write_cache(cached, self.cache_file)
        shown = _apply_pending(rows, cached["pending"])
        note = ""
        if cached["pending"]:
            note = "Some changes are still only here. They will go to every branch when the connection is back."
        apply_rows_to_compare(shown)
        return self._payload(shown, "remote" if not cached["pending"] else "copy", note)

    def ensure_seeded(self) -> dict:
        """Fill an empty shared table from the seed defaults, with history rows."""
        if not self.url or not self.key:
            return self.list_ledgers()
        self._flush_pending()
        try:
            rows = self._get_rows()
        except LedgerOffline:
            return self.list_ledgers()
        if rows:
            return self.list_ledgers()
        for ledger, word in DEFAULT_VAS_LEDGERS:
            item = {
                "op": "added",
                "ledger_name": display_ledger_name(ledger),
                "vas_name": display_ledger_name(word),
                "local_id": "seed-" + uuid.uuid4().hex,
            }
            try:
                self._apply_remote(item, {})
            except LedgerRejected:
                continue
            except LedgerOffline:
                break
        return self.list_ledgers()

    def save_ledger(self, ledger_name, vas_name, ledger_id="", client_id="") -> dict:
        name = display_ledger_name(ledger_name)
        word = display_ledger_name(vas_name)
        marker = (client_id or "").strip()

        def finish(payload):
            payload = dict(payload)
            if marker:
                payload["client_id"] = marker
            return payload

        if not name or not word:
            return finish(self._current("Type the Tally ledger and the Tracksheet VAS."))
        current = self._local_rows()
        folded = fold_ledger_name(name)
        for row in current:
            if row.get("id") == ledger_id:
                continue
            if fold_ledger_name(row.get("ledger_name")) == folded:
                return finish(self._current("That ledger is already on the list."))
        before = next((row for row in current if row.get("id") == ledger_id), None)
        if ledger_id and before is None:
            return finish(self._current("That ledger is not on the list."))
        op = "updated" if ledger_id else "added"
        if not marker:
            marker = ledger_id or "local-" + uuid.uuid4().hex
        item = {
            "op": op,
            "id": ledger_id or marker,
            "local_id": marker,
            "ledger_name": name,
            "vas_name": word,
            "ledger_name_before": (before or {}).get("ledger_name") or "",
            "vas_name_before": (before or {}).get("vas_name") or "",
            "updated_at": _now_stamp(),
        }
        return finish(self._commit(item))

    def remove_ledger(self, ledger_id, client_id="") -> dict:
        target = str(ledger_id or "").strip()
        marker = (client_id or target).strip()

        def finish(payload):
            payload = dict(payload)
            if marker:
                payload["client_id"] = marker
            return payload

        current = self._local_rows()
        before = next((row for row in current if row.get("id") == target), None)
        if before is None:
            return finish(self._current("That ledger is not on the list."))
        item = {
            "op": "removed",
            "id": target,
            "local_id": target,
            "ledger_name": before.get("ledger_name") or "",
            "vas_name": before.get("vas_name") or "",
            "ledger_name_before": before.get("ledger_name") or "",
            "vas_name_before": before.get("vas_name") or "",
        }
        return finish(self._commit(item))

    def _commit(self, item) -> dict:
        cached = read_cache(self.cache_file)
        if item["op"] == "removed" and str(item["id"]).startswith("local-"):
            cached["pending"] = [
                pending
                for pending in cached["pending"]
                if pending.get("local_id") != item["id"] and pending.get("id") != item["id"]
            ]
            write_cache(cached, self.cache_file)
            shown = _apply_pending(cached["rows"], cached["pending"])
            return self._payload(shown, "copy", "Removed here for now.")
        if not self.url or not self.key:
            return self._queue(item, cached, "The shared list is not connected here.")
        self._flush_pending()
        cached = read_cache(self.cache_file)
        if cached["pending"]:
            return self._queue(
                item,
                cached,
                "This change is saved here for now. It will go to every branch when the connection is back.",
            )
        try:
            saved_row = self._apply_remote(item, {})
        except LedgerOffline:
            return self._queue(
                item,
                cached,
                "This change is saved here for now. It will go to every branch when the connection is back.",
            )
        except LedgerRejected as error:
            return self._current(str(error))
        cached = read_cache(self.cache_file)
        rows = self._merge_into_rows(cached.get("rows") or [], item, saved_row, {})
        cached["rows"] = rows
        cached["pending"] = []
        _mark_downloaded(cached)
        write_cache(cached, self.cache_file)
        return self._payload(rows, "remote", "")

    def _queue(self, item, cached, note) -> dict:
        pending = list(cached.get("pending") or [])
        pending.append(item)
        cached["pending"] = pending
        write_cache(cached, self.cache_file)
        shown = _apply_pending(cached.get("rows") or [], pending)
        return self._payload(shown, "copy", note)

    def _local_rows(self) -> list:
        cached = read_cache(self.cache_file)
        return _apply_pending(cached["rows"], cached["pending"])

    def _shown_rows(self) -> list:
        if self.url and self.key:
            self._flush_pending()
            try:
                rows = self._get_rows()
                cached = read_cache(self.cache_file)
                cached["rows"] = rows
                _mark_downloaded(cached)
                write_cache(cached, self.cache_file)
                return _apply_pending(rows, cached["pending"])
            except LedgerOffline:
                pass
        cached = read_cache(self.cache_file)
        return _apply_pending(cached["rows"], cached["pending"])

    def _merge_into_rows(self, rows, item, saved_row, id_map) -> list:
        """Put a successful save or remove into the PC copy."""
        drop = {str(item.get("id") or ""), str(item.get("local_id") or "")}
        for key in list(drop):
            mapped = id_map.get(key)
            if mapped:
                drop.add(str(mapped))
        if isinstance(saved_row, dict):
            drop.add(str(saved_row.get("id") or ""))
        drop.discard("")
        merged = [
            dict(row)
            for row in rows
            if isinstance(row, dict) and str(row.get("id") or "") not in drop
        ]
        if item.get("op") != "removed" and isinstance(saved_row, dict):
            merged.append(
                {
                    "id": str(saved_row.get("id") or ""),
                    "ledger_name": str(saved_row.get("ledger_name") or ""),
                    "vas_name": str(saved_row.get("vas_name") or ""),
                    "updated_at": str(saved_row.get("updated_at") or ""),
                }
            )
        merged.sort(key=lambda row: fold_ledger_name(row.get("ledger_name")))
        return merged

    def _remote_row_for_name(self, ledger_name) -> dict | None:
        """Find the shared row for this ledger name, if the list can be reached."""
        try:
            remote_rows = self._get_rows()
        except LedgerOffline:
            return None
        folded = fold_ledger_name(ledger_name)
        for row in remote_rows:
            if fold_ledger_name(row.get("ledger_name")) == folded:
                return {
                    "id": str(row.get("id") or ""),
                    "ledger_name": str(row.get("ledger_name") or ""),
                    "vas_name": str(row.get("vas_name") or ""),
                    "updated_at": str(row.get("updated_at") or ""),
                }
        return None

    def _flush_pending(self) -> None:
        cached = read_cache(self.cache_file)
        pending = list(cached["pending"])
        if not pending or not self.url or not self.key:
            return
        id_map = {}
        rows = [dict(row) for row in cached.get("rows") or [] if isinstance(row, dict)]
        remaining = []
        changed = False
        index = 0
        while index < len(pending):
            item = pending[index]
            try:
                saved_row = self._apply_remote(item, id_map)
            except LedgerOffline:
                remaining.extend(pending[index:])
                break
            except LedgerRejected:
                if item.get("op") == "added":
                    # Another PC already has this ledger. Drop the pending add.
                    remote = self._remote_row_for_name(item.get("ledger_name"))
                    if remote is not None:
                        server_id = remote.get("id") or ""
                        if item.get("local_id") and server_id:
                            id_map[item["local_id"]] = server_id
                        if item.get("id") and server_id:
                            id_map[item["id"]] = server_id
                        rows = self._merge_into_rows(rows, item, remote, id_map)
                    changed = True
                    index += 1
                    continue
                remaining.extend(pending[index:])
                break
            rows = self._merge_into_rows(rows, item, saved_row, id_map)
            changed = True
            index += 1
        remapped = []
        for item in remaining:
            kept = dict(item)
            old_id = kept.get("id")
            if old_id in id_map:
                kept["id"] = id_map[old_id]
            old_local = kept.get("local_id")
            if old_local in id_map and kept.get("op") != "added":
                kept["local_id"] = id_map[old_local]
            remapped.append(kept)
        if not changed and remapped == list(cached.get("pending") or []):
            return
        cached["rows"] = rows
        cached["pending"] = remapped
        if changed:
            _mark_downloaded(cached)
        write_cache(cached, self.cache_file)

    def _apply_remote(self, item, id_map) -> dict | None:
        op = item.get("op")
        target = id_map.get(item.get("id"), item.get("id"))
        if op == "added":
            made = self._request(
                "POST",
                "/vas_ledgers",
                {"ledger_name": item["ledger_name"], "vas_name": item["vas_name"]},
            )
            row = made[0] if isinstance(made, list) and made else {}
            server_id = row.get("id") or ""
            if item.get("local_id"):
                id_map[item["local_id"]] = server_id
            self._write_history(
                server_id,
                "added",
                "",
                item["ledger_name"],
                "",
                item["vas_name"],
            )
            return self._saved_row(made, item, server_id)
        if op == "updated":
            payload = self._request(
                "PATCH",
                "/vas_ledgers?id=eq." + str(target),
                {"ledger_name": item["ledger_name"], "vas_name": item["vas_name"]},
            )
            self._write_history(
                target,
                "updated",
                item.get("ledger_name_before") or "",
                item["ledger_name"],
                item.get("vas_name_before") or "",
                item["vas_name"],
            )
            return self._saved_row(payload, item, str(target))
        self._request("DELETE", "/vas_ledgers?id=eq." + str(target))
        self._write_history(
            target,
            "removed",
            item.get("ledger_name_before") or item.get("ledger_name") or "",
            "",
            item.get("vas_name_before") or item.get("vas_name") or "",
            "",
        )
        return None

    def _saved_row(self, payload, item, row_id="") -> dict:
        chosen = None
        rows = payload if isinstance(payload, list) else []
        wanted = str(row_id or "")
        for row in rows:
            if isinstance(row, dict) and wanted and str(row.get("id") or "") == wanted:
                chosen = row
                break
        if chosen is None:
            for row in rows:
                if isinstance(row, dict):
                    chosen = row
                    break
        chosen = chosen or {}
        updated = str(chosen.get("updated_at") or "") or _now_stamp()
        return {
            "id": str(chosen.get("id") or row_id or item.get("id") or ""),
            "ledger_name": chosen.get("ledger_name") or item.get("ledger_name") or "",
            "vas_name": chosen.get("vas_name") or item.get("vas_name") or "",
            "updated_at": updated,
        }

    def _write_history(self, ledger_id, action, before_name, after_name, before_word, after_word) -> None:
        if not ledger_id or str(ledger_id).startswith("local-"):
            return
        try:
            self._request(
                "POST",
                "/vas_ledger_changes",
                {
                    "ledger_id": ledger_id,
                    "computer_name": self.computer_name,
                    "action": action,
                    "ledger_name_before": before_name or None,
                    "ledger_name_after": after_name or None,
                    "vas_name_before": before_word or None,
                    "vas_name_after": after_word or None,
                },
            )
        except (LedgerOffline, LedgerRejected):
            # The ledger row already saved. Do not re-queue the whole change.
            return

    def _get_rows(self) -> list:
        payload = self._request(
            "GET",
            "/vas_ledgers?select=id,ledger_name,vas_name,updated_at&order=ledger_name.asc",
        )
        if not isinstance(payload, list):
            return []
        return [
            {
                "id": row.get("id") or "",
                "ledger_name": row.get("ledger_name") or "",
                "vas_name": row.get("vas_name") or "",
                "updated_at": row.get("updated_at") or "",
            }
            for row in payload
            if isinstance(row, dict)
        ]

    def _request(self, method, path, body=None):
        if self.transport is not None:
            status, payload = self.transport(method, path, body)
        else:
            status, payload = self._http(method, path, body)
        if status == 409:
            raise LedgerRejected("That ledger is already on the list.")
        if status >= 400:
            message = ""
            if isinstance(payload, dict):
                message = str(payload.get("message") or "")
            if "duplicate" in message.lower() or "23505" in message:
                raise LedgerRejected("That ledger is already on the list.")
            raise LedgerOffline("The shared list could not be reached.")
        return payload

    def _http(self, method, path, body):
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self.url + "/rest/v1" + path,
            data=data,
            method=method,
            headers={
                "apikey": self.key,
                "Authorization": "Bearer " + self.key,
                "Content-Type": "application/json",
                "Prefer": "return=representation",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
                raw = response.read().decode("utf-8")
                return response.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            raw = error.read().decode("utf-8", "replace")
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                payload = {"message": raw[:200]}
            return error.code, payload
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise LedgerOffline(str(error)) from error

    def _current(self, note) -> dict:
        cached = read_cache(self.cache_file)
        shown = _apply_pending(cached["rows"], cached["pending"])
        source = "remote" if self.url and self.key and not cached["pending"] else "copy"
        return self._payload(shown, source, note)

    def _payload(self, rows, source, note) -> dict:
        clean = []
        for row in rows:
            clean.append(
                {
                    "id": str(row.get("id") or ""),
                    "ledger_name": str(row.get("ledger_name") or ""),
                    "vas_name": str(row.get("vas_name") or ""),
                    "updated_at": str(row.get("updated_at") or ""),
                }
            )
        apply_rows_to_compare(clean)
        return {
            "rows": clean,
            "words": vas_words(clean),
            "source": source,
            "note": note,
        }
