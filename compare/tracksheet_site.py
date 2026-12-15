"""Read and update job cards on the Aryabhangy tracksheet site.

The website address chooses the site. The hosted demo uses its own save.
The original Tracksheet prefers LIVE_JC_TOKEN for Job Cards (561) read/write,
and falls back to LIVE_WRITE_TOKEN when the JC token is missing or Baserow
refuses it. LIVE_WRITE_TOKEN alone updates Tally Vouchers (880). Load both
from the environment or a local gitignored `.env` — do not commit live tokens.
"""

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta
from pathlib import Path

from compare.normalize import (
    as_date,
    as_text,
    bill_number,
    financial_year,
    format_amount,
    job_card,
    loose_plate,
    vehicle_cell,
)
from compare.records import Record


def _load_dotenv():
    """Pull KEY=value lines from a local `.env` when the process env is empty."""
    candidates = (
        Path(__file__).resolve().parents[1] / ".env",
        Path.cwd() / ".env",
    )
    for path in candidates:
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
        return


_load_dotenv()

LIVE_SITE = "https://track.aryabhangymotors.com"
LIVE_DATABASE = "https://tracksheet.aryabhangymotors.com"
DEMO_TOKEN = "local-trackdemo-token"
# Original Job Cards (561) — from env / .env; write when Baserow enables it.
LIVE_JC_TOKEN = os.environ.get("LIVE_JC_TOKEN", "").strip()
# Original Tally Vouchers (880) — from env / .env.
LIVE_WRITE_TOKEN = os.environ.get("LIVE_WRITE_TOKEN", "").strip()
LIVE_HOSTS = frozenset({"track.aryabhangymotors.com", "tracksheet.aryabhangymotors.com"})
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})
SITE = LIVE_SITE
DATABASE = LIVE_DATABASE
_demo_confirmed = False
TABLE_ID = 561
TALLY_VOUCHERS_TABLE_ID = 880
# In-process demo/practice sink for Tally Vouchers (key = number + branch).
_demo_voucher_store = {}
DATE_FIELD = 5256
JC_FIELD = 5253
# Baserow field ids for Tally Vouchers upsert filters (resolved lazily).
_voucher_number_field_id = None
_voucher_branch_field_id = None
MAX_DAYS = 31
MAX_PAGES = 20
# Parallel HTTP reads — most compare time is waiting on the site.
_DAY_WORKERS = 8
_JC_WORKERS = 10


class SiteError(RuntimeError):
    pass


def apply_website(website):
    """Point later Tracksheet reads at this address.

    The hosted demo serves its own job cards. The original Tracksheet keeps
    its database address. An address on this computer is not a Tracksheet.
    """
    global SITE, DATABASE, _demo_confirmed
    origin = _origin(website)
    SITE = origin
    _demo_confirmed = False
    if _is_live_host(origin):
        SITE = LIVE_SITE
        DATABASE = LIVE_DATABASE
    elif _is_local_host(origin):
        DATABASE = origin
    else:
        DATABASE = LIVE_DATABASE
    return origin


def confirm_site(timeout=8):
    """True when Write may save on the website that is selected."""
    global DATABASE, _demo_confirmed
    _demo_confirmed = False
    if _is_local_host(SITE):
        return False
    if _is_live_host(SITE):
        DATABASE = LIVE_DATABASE
        return _original_write_ready()
    try:
        token = _token(timeout, attempts=1)
    except SiteError:
        DATABASE = SITE
        return False
    if token == DEMO_TOKEN and not _is_live_host(SITE):
        DATABASE = SITE
        _demo_confirmed = True
        return True
    DATABASE = LIVE_DATABASE
    return False


def can_save_site():
    """True for the hosted demo, or the original site when its token is set."""
    if _is_local_host(SITE):
        return False
    if _is_live_host(SITE):
        return _original_write_ready()
    return _demo_confirmed


def save_blocked_reason():
    if _is_local_host(SITE):
        return "Use the demo Tracksheet or the original Tracksheet address."
    if _is_live_host(SITE):
        return "Write stays off for the original Tracksheet until the update token is in the app."
    return "Saving is only allowed on the hosted demo or the original Tracksheet."


def is_practice_site(website=None):
    origin = _origin(website) if website else SITE
    return _is_local_host(origin)


def _original_jc_token():
    return str(LIVE_JC_TOKEN).strip()


def _original_voucher_token():
    return str(LIVE_WRITE_TOKEN).strip()


def _jc_api_token():
    """Token for Job Cards (561): prefer JC token, else the voucher write token."""
    return _original_jc_token() or _original_voucher_token()


def _baserow_table_permission_denied(error):
    """True when Baserow rejected the token for this table."""
    if not isinstance(error, urllib.error.HTTPError):
        return False
    if error.code in (401, 403):
        return True
    try:
        detail = error.read().decode("utf-8", "replace")
    except Exception:
        detail = ""
    # Body can only be read once; stash for callers that need the message.
    error._aryabhangy_body = detail  # type: ignore[attr-defined]
    return "ERROR_NO_PERMISSION_TO_TABLE" in detail or "permission" in detail.lower()


def _http_error_detail(error):
    """HTTPError body, including any body already consumed by permission checks."""
    cached = getattr(error, "_aryabhangy_body", None)
    if cached is not None:
        return str(cached).strip()
    try:
        return error.read().decode("utf-8", "replace").strip()
    except Exception:
        return ""


def _original_write_ready():
    """True when any original-site write token is present (JC and/or vouchers)."""
    return bool(_original_jc_token() or _original_voucher_token())


def _is_live_host(website):
    return _host(website) in LIVE_HOSTS


def _is_local_host(website):
    return _host(website) in LOCAL_HOSTS


def _refuse_local():
    if _is_local_host(SITE):
        raise SiteError(save_blocked_reason())


def _host(website):
    return (urllib.parse.urlparse(website).hostname or "").lower()


def write_practice_cards(cards, timeout=60):
    """Save Bill #, Labour, Spares, Total, and VAS on the selected site."""
    if _is_local_host(SITE):
        raise SiteError(save_blocked_reason())
    if _is_live_host(SITE):
        return _write_original_cards(cards, timeout)
    if not can_save_site() or _is_live_host(DATABASE):
        raise SiteError(save_blocked_reason())
    target = SITE.rstrip("/")
    payload = json.dumps({"cards": cards}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        target + "/api/local/fill",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "AryabhangyCompare",
            "Authorization": "Token " + DEMO_TOKEN,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        message = "The practice copy refused the update."
        try:
            parsed = json.loads(detail)
            if isinstance(parsed, dict) and parsed.get("error"):
                message = str(parsed["error"])
        except json.JSONDecodeError:
            if detail.strip():
                message = detail.strip()
        raise SiteError(message) from error
    except SiteError:
        raise
    except Exception as error:
        raise SiteError(
            "The Tracksheet did not answer. Start it, then try again."
        ) from error
    if not isinstance(body, dict):
        raise SiteError("The Tracksheet returned an unexpected reply.")
    return body


def write_tally_vouchers(payloads, timeout=60):
    """Upsert Tally Vouchers by Voucher Number + Branch.

    Live Baserow table 880 when the write token is set. Demo/practice uses an
    in-process store (and best-effort POST to /api/local/vouchers).
    """
    from compare.tally_vouchers import voucher_upsert_key

    if _is_local_host(SITE):
        raise SiteError(save_blocked_reason())
    cleaned = []
    for item in payloads or []:
        if not isinstance(item, dict):
            continue
        number, branch = voucher_upsert_key(item)
        if not number:
            continue
        cleaned.append(item)
    if not cleaned:
        return {"updated": 0, "results": []}
    if _is_live_host(SITE):
        return _write_original_tally_vouchers(cleaned, timeout)
    if not can_save_site() or _is_live_host(DATABASE):
        raise SiteError(save_blocked_reason())
    return _write_demo_tally_vouchers(cleaned, timeout)


def _write_demo_tally_vouchers(payloads, timeout):
    """Practice sink: memory store + demo /api/local/vouchers (Neon on Vercel)."""
    """Persist vouchers on the demo Tracksheet. Fail if the site does not save."""
    from compare.tally_vouchers import voucher_upsert_key

    target = SITE.rstrip("/")
    body = json.dumps({"vouchers": payloads}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        target + "/api/local/vouchers",
        data=body,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "AryabhangyCompare",
            "Authorization": "Token " + DEMO_TOKEN,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=min(timeout, 15)) as response:
            remote = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        message = "The demo Tracksheet refused the voucher update."
        try:
            parsed = json.loads(detail)
            if isinstance(parsed, dict) and parsed.get("error"):
                message = str(parsed["error"])
        except json.JSONDecodeError:
            if detail.strip():
                message = detail.strip()
        raise SiteError(message) from error
    except SiteError:
        raise
    except Exception as error:
        raise SiteError(
            "The demo Tracksheet did not save the vouchers. Check the site, then try again."
        ) from error
    if not isinstance(remote, dict) or "updated" not in remote:
        raise SiteError("The demo Tracksheet returned an unexpected voucher reply.")
    for payload in payloads:
        key = voucher_upsert_key(payload)
        _demo_voucher_store[key] = dict(payload)
    return remote

def _voucher_field_ids(token, timeout):
    """Resolve Baserow field ids for Voucher Number and Branch on table 880."""
    global _voucher_number_field_id, _voucher_branch_field_id
    if _voucher_number_field_id and _voucher_branch_field_id:
        return _voucher_number_field_id, _voucher_branch_field_id
    fields = _get(
        f"/api/database/fields/table/{TALLY_VOUCHERS_TABLE_ID}/",
        token,
        timeout,
    )
    items = fields if isinstance(fields, list) else fields.get("results") or []
    number_id = None
    branch_id = None
    for field in items:
        name = str(field.get("name") or "")
        if name == "Voucher Number":
            number_id = field.get("id")
        elif name == "Branch":
            branch_id = field.get("id")
    if not number_id or not branch_id:
        raise SiteError(
            "Tally Vouchers table 880 is missing Voucher Number or Branch fields."
        )
    _voucher_number_field_id = number_id
    _voucher_branch_field_id = branch_id
    return number_id, branch_id


def _find_tally_voucher_row(payload, token, timeout):
    from compare.tally_vouchers import voucher_upsert_key

    number, branch = voucher_upsert_key(payload)
    number_id, branch_id = _voucher_field_ids(token, timeout)
    query = (
        f"/api/database/rows/table/{TALLY_VOUCHERS_TABLE_ID}/"
        f"?user_field_names=true&size=20&page=1"
        f"&filter__field_{number_id}__equal={urllib.parse.quote(number)}"
        f"&filter__field_{branch_id}__equal={urllib.parse.quote(branch)}"
    )
    data = _get(query, token, timeout)
    rows = data.get("results") or []
    for row in rows:
        if str(row.get("Voucher Number") or "").strip() != number:
            continue
        row_branch = row.get("Branch")
        if isinstance(row_branch, dict):
            row_branch = row_branch.get("value")
        if str(row_branch or "").strip() != branch:
            continue
        try:
            return int(row.get("id") or 0)
        except (TypeError, ValueError):
            return 0
    return 0


def _baserow_write_body(payload):
    """JSON body for Baserow; drop None so blank number fields stay empty."""
    body = {}
    for key, value in payload.items():
        if value is None:
            continue
        if key == "Job Card Row" and value == "":
            continue
        body[key] = value
    return body


def _write_original_tally_vouchers(payloads, timeout):
    """Create or PATCH rows on Baserow Tally Vouchers (table 880)."""
    from compare.tally_vouchers import voucher_upsert_key

    token = _original_voucher_token()
    if not token:
        raise SiteError(save_blocked_reason())
    results = []
    updated = 0
    for payload in payloads:
        number, branch = voucher_upsert_key(payload)
        key = {"voucher_number": number, "branch": branch}
        try:
            row_id = _find_tally_voucher_row(payload, token, timeout)
            body = json.dumps(
                _baserow_write_body(payload), ensure_ascii=False
            ).encode("utf-8")
            if row_id > 0:
                url = (
                    f"{DATABASE.rstrip('/')}/api/database/rows/table/"
                    f"{TALLY_VOUCHERS_TABLE_ID}/{row_id}/?user_field_names=true"
                )
                method = "PATCH"
            else:
                url = (
                    f"{DATABASE.rstrip('/')}/api/database/rows/table/"
                    f"{TALLY_VOUCHERS_TABLE_ID}/?user_field_names=true"
                )
                method = "POST"
            request = urllib.request.Request(
                url,
                data=body,
                headers={
                    "Authorization": "Token " + token,
                    "Content-Type": "application/json",
                    "User-Agent": "AryabhangyCompare",
                },
                method=method,
            )
            with urllib.request.urlopen(request, timeout=timeout) as response:
                response.read()
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace").strip()
            results.append(
                {
                    "ok": False,
                    **key,
                    "error": detail or "The Tally Vouchers table refused the update.",
                }
            )
            continue
        except SiteError as error:
            results.append({"ok": False, **key, "error": str(error)})
            continue
        except Exception:
            results.append(
                {
                    "ok": False,
                    **key,
                    "error": "The Tally Vouchers table did not answer.",
                }
            )
            continue
        updated += 1
        results.append({"ok": True, **key})
    return {"updated": updated, "results": results}


def _patch_original_card(row_id, payload, token, timeout):
    """PATCH one Job Cards row with the given Baserow token."""
    request = urllib.request.Request(
        f"{DATABASE.rstrip('/')}/api/database/rows/table/{TABLE_ID}/{row_id}/?user_field_names=true",
        data=payload,
        headers={
            "Authorization": "Token " + token,
            "Content-Type": "application/json",
            "User-Agent": "AryabhangyCompare",
        },
        method="PATCH",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        response.read()


def _write_original_cards(cards, timeout):
    """Update the read row on the original Tracksheet Job Cards table (561).

    Prefers LIVE_JC_TOKEN; if Baserow refuses that token, retries once with
    LIVE_WRITE_TOKEN. Same row id and fields either way — never creates a row.
    """
    primary = _jc_api_token()
    if not primary:
        raise SiteError(save_blocked_reason())
    fallback = _original_voucher_token()
    if fallback and fallback == primary:
        fallback = ""
    results = []
    updated = 0
    for card in cards or []:
        job = str(card.get("job_card") or "")
        key = str(card.get("key") or job)
        try:
            row_id = int(card.get("sheet_row_id") or 0)
        except (TypeError, ValueError):
            row_id = 0
        if row_id <= 0:
            results.append(
                {
                    "ok": False,
                    "key": key,
                    "job_card": job,
                    "error": "This job card has no row to update.",
                }
            )
            continue
        payload = json.dumps(
            {
                "Bill Number": card.get("bill") or "",
                "Labour": card.get("labour") or "",
                "Spares": card.get("spares") or "",
                "Bill Amount": card.get("total") or "",
                "VAS Canvassed": card.get("vas") or "",
            },
            ensure_ascii=False,
        ).encode("utf-8")
        try:
            _patch_original_card(row_id, payload, primary, timeout)
        except urllib.error.HTTPError as error:
            denied = _baserow_table_permission_denied(error)
            detail = _http_error_detail(error)
            if fallback and _original_jc_token() and denied:
                try:
                    _patch_original_card(row_id, payload, fallback, timeout)
                except urllib.error.HTTPError as retry_error:
                    detail = _http_error_detail(retry_error)
                    results.append(
                        {
                            "ok": False,
                            "key": key,
                            "job_card": job,
                            "error": detail
                            or "The original Tracksheet refused the update.",
                        }
                    )
                    continue
                except Exception:
                    results.append(
                        {
                            "ok": False,
                            "key": key,
                            "job_card": job,
                            "error": "The original Tracksheet did not answer.",
                        }
                    )
                    continue
            else:
                results.append(
                    {
                        "ok": False,
                        "key": key,
                        "job_card": job,
                        "error": detail
                        or "The original Tracksheet refused the update.",
                    }
                )
                continue
        except Exception:
            results.append(
                {
                    "ok": False,
                    "key": key,
                    "job_card": job,
                    "error": "The original Tracksheet did not answer.",
                }
            )
            continue
        updated += 1
        results.append({"ok": True, "key": key, "job_card": job})
    return {"updated": updated, "results": results}


def probe_website(timeout=8):
    """True when the chosen website returns its Tracksheet config. Read-only."""
    if _is_local_host(SITE):
        return False, save_blocked_reason()
    request = urllib.request.Request(
        SITE + "/config.js",
        headers={"User-Agent": "AryabhangyCompare"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            text = response.read().decode("utf-8", "replace")
    except Exception:
        return False, "Unable to reach the Tracksheet website."
    if "TRACKSHEET_TOKEN" not in text:
        return False, "The website is reachable, but it is not a Tracksheet."
    return True, "Tracksheet website is reachable."


def _origin(website):
    text = as_text(website).rstrip("/")
    parsed = urllib.parse.urlparse(text)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Enter a website address starting with http:// or https://.")
    return f"{parsed.scheme}://{parsed.netloc}"


def branch_names(timeout=30):
    """Branch names from the tracksheet Branch field. Read-only."""
    _refuse_local()
    token = _token(timeout)
    data = _get(f"/api/database/fields/table/{TABLE_ID}/", token, timeout)
    if not isinstance(data, list):
        raise SiteError("The tracksheet site did not return the branch list.")
    for field in data:
        if as_text(field.get("name")) != "Branch":
            continue
        names = []
        for option in field.get("select_options") or []:
            value = as_text(option.get("value"))
            if value and value not in names:
                names.append(value)
        if not names:
            raise SiteError("The tracksheet site has no branches.")
        return names
    raise SiteError("The tracksheet site has no Branch field.")


def job_cards(start, end, timeout=30, progress=None):
    _refuse_local()
    if start is None or end is None:
        raise SiteError("Choose a From date and a To date.")
    if end < start:
        raise SiteError("From date is after To date.")
    if (end - start).days > MAX_DAYS:
        raise SiteError("Choose 31 days or fewer.")
    token = _token(timeout)
    days = []
    day = start
    while day <= end:
        days.append(day)
        day += timedelta(days=1)

    def fetch_day(on):
        return on, _rows_on(on, token, timeout)

    by_day = {}
    workers = max(1, min(_DAY_WORKERS, len(days)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fetch_day, on) for on in days]
        for future in as_completed(futures):
            on, rows = future.result()
            by_day[on] = rows
            if progress is not None:
                progress(on, sum(len(by_day[d]) for d in by_day))

    records = []
    number = 1
    for on in days:
        for row in by_day.get(on, []):
            records.append(_record(row, number))
            number += 1
    return records


def job_cards_by_numbers(numbers, timeout=30, progress=None):
    """Fetch Tracksheet rows for these JC numbers on any date. Read-only.

    Used when a Hirise bill falls in From–To but the Job Card Date is outside
    that window (open-date vs bill-date).
    """
    _refuse_local()
    wanted = []
    seen = set()
    for value in numbers or []:
        card = job_card(value)
        if card and card not in seen:
            seen.add(card)
            wanted.append(card)
    if not wanted:
        return []
    token = _token(timeout)

    def fetch_card(card):
        return card, _rows_for_jc(card, token, timeout)

    by_card = {}
    workers = max(1, min(_JC_WORKERS, len(wanted)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fetch_card, card) for card in wanted]
        for future in as_completed(futures):
            card, rows = future.result()
            by_card[card] = rows
            if progress is not None:
                progress(card, sum(len(by_card[c]) for c in by_card))

    records = []
    number = 1
    for card in wanted:
        for row in by_card.get(card, []):
            records.append(_record(row, number))
            number += 1
    return records


def _token(timeout, attempts=3):
    # Original Tracksheet Job Cards: JC token, else voucher token as fallback.
    if _is_live_host(SITE):
        jc = _jc_api_token()
        if jc:
            return jc
    request = urllib.request.Request(
        SITE + "/config.js", headers={"User-Agent": "AryabhangyCompare"}
    )
    last_error = None
    text = ""
    for attempt in range(attempts):
        try:
            text = urllib.request.urlopen(request, timeout=timeout).read().decode(
                "utf-8", "replace"
            )
            break
        except (TimeoutError, urllib.error.URLError, OSError) as error:
            last_error = error
            if attempt + 1 >= attempts:
                raise SiteError("The tracksheet site could not be reached.") from error
            time.sleep(0.6 * (attempt + 1))
        except Exception as error:
            raise SiteError("The tracksheet site could not be reached.") from error
    else:
        raise SiteError("The tracksheet site could not be reached.") from last_error
    match = re.search(r'TRACKSHEET_TOKEN\s*=\s*"([^"]+)"', text)
    if not match or match.group(1) in {"", "PASTE_DB_TOKEN_HERE", "MISSING_CONFIG_JS"}:
        raise SiteError("The tracksheet site did not allow this read.")
    return match.group(1)


def _rows_on(day, token, timeout):
    query = (
        f"/api/database/rows/table/{TABLE_ID}/"
        f"?user_field_names=true&size=200&page=1"
        f"&filter__field_{DATE_FIELD}__date_equal={day.isoformat()}"
    )
    return _paged_rows(query, token, timeout)


def _rows_for_jc(card, token, timeout):
    query = (
        f"/api/database/rows/table/{TABLE_ID}/"
        f"?user_field_names=true&size=200&page=1"
        f"&filter__field_{JC_FIELD}__equal={card}"
    )
    return _paged_rows(query, token, timeout)


def _paged_rows(query, token, timeout):
    rows = []
    for _page in range(MAX_PAGES):
        data = _get(query, token, timeout)
        rows.extend(data.get("results") or [])
        nxt = data.get("next") or ""
        if not nxt:
            return rows
        if not nxt.startswith(DATABASE):
            raise SiteError("The tracksheet site returned an unexpected next page.")
        query = nxt[len(DATABASE) :]
    raise SiteError("The tracksheet site returned more pages than this read allows.")


def _get(path, token, timeout, attempts=3):
    request = urllib.request.Request(
        DATABASE + path,
        headers={"Authorization": "Token " + token, "User-Agent": "AryabhangyCompare"},
    )
    last_error = None
    for attempt in range(attempts):
        try:
            raw = urllib.request.urlopen(request, timeout=timeout).read().decode(
                "utf-8", "replace"
            )
            break
        except (TimeoutError, urllib.error.URLError, OSError) as error:
            last_error = error
            if attempt + 1 >= attempts:
                raise SiteError(
                    "The tracksheet site did not return the job cards."
                ) from error
            time.sleep(0.6 * (attempt + 1))
        except Exception as error:
            raise SiteError(
                "The tracksheet site did not return the job cards."
            ) from error
    else:
        raise SiteError(
            "The tracksheet site did not return the job cards."
        ) from last_error
    try:
        return json.loads(raw)
    except json.JSONDecodeError as error:
        raise SiteError(
            "The tracksheet site returned a reply that could not be read."
        ) from error


def _record(row, number):
    on = as_date(row.get("Date"))
    registration = row.get("Registration")
    vehicle = vehicle_cell(registration)
    return Record(
        source="tracksheet",
        branch=_choice(row.get("Branch")),
        on=on,
        financial_year=financial_year(on),
        job_card=job_card(row.get("JC Number")),
        vehicle=vehicle,
        plate_text="" if vehicle else loose_plate(registration),
        customer=as_text(row.get("Customer Name")),
        bill=bill_number(row.get("Bill Number")),
        amount=format_amount(row.get("Bill Amount")),
        voucher_type="",
        status=_choice(row.get("Status")),
        service=_choice(row.get("Service Type")),
        adviser=as_text(row.get("Adviser")),
        row_number=number,
        phone=as_text(row.get("Customer Phone")),
        model=as_text(row.get("Model")),
        booking=_choice(row.get("Booking Source")),
        technician=as_text(row.get("Technician")),
        labour=format_amount(row.get("Labour")),
        spares=format_amount(row.get("Spares")),
        vas=_multi(row.get("VAS Canvassed")),
        payment=_choice(row.get("Payment Mode")),
        items=_items(row.get("Items")),
        sheet_row_id=_row_id(row),
    )


def _row_id(row):
    try:
        return int(row.get("id") or 0)
    except (TypeError, ValueError):
        return 0


def _choice(value):
    if isinstance(value, dict):
        return as_text(value.get("value"))
    return as_text(value)


def _items(value):
    """Item names as stored. Newlines stay so a comma inside a name is one item."""
    if isinstance(value, list):
        lines = []
        for item in value:
            if isinstance(item, dict):
                text = as_text(item.get("value"))
            else:
                text = as_text(item)
            if text and text not in lines:
                lines.append(text)
        return "\n".join(lines)
    return as_text(value)


def _multi(value):
    if isinstance(value, list):
        names = []
        for item in value:
            if isinstance(item, dict):
                text = as_text(item.get("value"))
            else:
                text = as_text(item)
            if text and text not in names:
                names.append(text)
        return ", ".join(names)
    return as_text(value)
