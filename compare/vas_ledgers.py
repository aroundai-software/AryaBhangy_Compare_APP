"""Shared VAS ledger list.

Compare still maps bills with the names in the program. This module only
reads and saves the shared list, and keeps a copy on the PC.
"""

from __future__ import annotations

import json
import os
import re
import socket
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from compare.money import _VAS_LEDGERS

_TIMEOUT = 5


class LedgerRejected(Exception):
    """The shared list refused this save."""


class LedgerOffline(Exception):
    """The shared list could not be reached."""


def vas_words() -> list[str]:
    """Tracksheet VAS words a ledger can point at."""
    words = []
    for _ledger, word in _VAS_LEDGERS:
        if word not in words:
            words.append(word)
    return words


def fold_ledger_name(name) -> str:
    """Capitals and extra spaces are the same ledger."""
    return re.sub(r"\s+", " ", str(name or "").strip()).lower()


def display_ledger_name(name) -> str:
    return re.sub(r"\s+", " ", str(name or "").strip())


def _now_stamp() -> str:
    """India time, used when the save reply has no clock time of its own."""
    return datetime.now(ZoneInfo("Asia/Kolkata")).replace(microsecond=0).isoformat()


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


def _apply_pending(rows, pending) -> list:
    shown = [dict(row) for row in rows if isinstance(row, dict)]
    for item in pending:
        if not isinstance(item, dict):
            continue
        op = item.get("op")
        if op == "added":
            shown.append(
                {
                    "id": item.get("local_id") or "",
                    "ledger_name": item.get("ledger_name") or "",
                    "vas_name": item.get("vas_name") or "",
                }
            )
        elif op == "updated":
            target = item.get("id") or ""
            for row in shown:
                if row.get("id") == target:
                    row["ledger_name"] = item.get("ledger_name") or row.get("ledger_name")
                    row["vas_name"] = item.get("vas_name") or row.get("vas_name")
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
            note = "Some changes are still on this PC. They will be saved when the connection is back."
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
            return self._payload(
                _apply_pending(cached["rows"], cached["pending"]),
                "copy",
                "The shared list is not connected on this PC.",
            )
        self._flush_pending()
        cached = read_cache(self.cache_file)
        try:
            rows = self._get_rows()
        except LedgerOffline:
            return self._payload(
                _apply_pending(cached["rows"], cached["pending"]),
                "copy",
                "Showing the last downloaded list. The shared list could not be reached.",
            )
        cached["rows"] = rows
        write_cache(cached, self.cache_file)
        shown = _apply_pending(rows, cached["pending"])
        note = ""
        if cached["pending"]:
            note = "Some changes are still on this PC. They will be saved when the connection is back."
        return self._payload(shown, "remote" if not cached["pending"] else "copy", note)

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
            return self._payload(shown, "copy", "Removed on this PC.")
        if not self.url or not self.key:
            return self._queue(item, cached, "The shared list is not connected on this PC.")
        self._flush_pending()
        cached = read_cache(self.cache_file)
        if cached["pending"]:
            return self._queue(
                item,
                cached,
                "This change is on this PC. It will be saved when the connection is back.",
            )
        try:
            saved_row = self._apply_remote(item, {})
        except LedgerOffline:
            return self._queue(
                item,
                cached,
                "This change is on this PC. It will be saved when the connection is back.",
            )
        except LedgerRejected as error:
            return self._current(str(error))
        cached = read_cache(self.cache_file)
        drop = {str(item.get("id") or ""), str(item.get("local_id") or "")}
        if isinstance(saved_row, dict):
            drop.add(str(saved_row.get("id") or ""))
        drop.discard("")
        rows = [
            row
            for row in cached.get("rows") or []
            if isinstance(row, dict) and str(row.get("id") or "") not in drop
        ]
        if item["op"] != "removed" and isinstance(saved_row, dict):
            rows.append(saved_row)
        rows.sort(key=lambda row: fold_ledger_name(row.get("ledger_name")))
        cached["rows"] = rows
        cached["pending"] = []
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
                write_cache(cached, self.cache_file)
                return _apply_pending(rows, cached["pending"])
            except LedgerOffline:
                pass
        cached = read_cache(self.cache_file)
        return _apply_pending(cached["rows"], cached["pending"])

    def _flush_pending(self) -> None:
        cached = read_cache(self.cache_file)
        pending = list(cached["pending"])
        if not pending or not self.url or not self.key:
            return
        id_map = {}
        done = 0
        for item in pending:
            try:
                self._apply_remote(item, id_map)
            except (LedgerOffline, LedgerRejected):
                break
            done += 1
        if done:
            cached["pending"] = pending[done:]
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
        return {
            "rows": clean,
            "words": vas_words(),
            "source": source,
            "note": note,
        }
