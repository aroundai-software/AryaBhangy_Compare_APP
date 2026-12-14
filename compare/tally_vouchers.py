"""Map Compare vouchers to the Tracksheet Tally Vouchers table (Baserow 880)."""

from __future__ import annotations

from compare.money import parse_amount
from compare.normalize import as_text


def _money_or_none(value):
    """Baserow number fields: float when stated, else None (blank)."""
    text = as_text(value).strip()
    if not text:
        return None
    amount = parse_amount(text)
    if amount == 0 and text not in {"0", "0.0", "0.00"}:
        # Non-numeric garbage — omit rather than write 0.
        if not any(ch.isdigit() for ch in text):
            return None
    return round(amount, 2)


def _row_id_or_blank(value):
    try:
        row_id = int(value or 0)
    except (TypeError, ValueError):
        return ""
    return row_id if row_id > 0 else ""


def tally_voucher_payload(row) -> dict | None:
    """Baserow field map for one voucher. None when Voucher Number is missing."""
    number = as_text(getattr(row, "voucher_number", "")).strip()
    if not number:
        return None
    labour = _money_or_none(getattr(row, "labour", ""))
    spares = _money_or_none(getattr(row, "spares", ""))
    total = _money_or_none(getattr(row, "total", ""))
    items = as_text(getattr(row, "items", "") or "").replace("\r\n", "\n").strip()
    ledger_lines = as_text(getattr(row, "ledger_lines", "") or "").replace("\r\n", "\n").strip()
    return {
        "Voucher Number": number,
        "Date": as_text(getattr(row, "when", "")).strip(),
        "Branch": as_text(getattr(row, "branch", "")).strip(),
        "Voucher Type": as_text(getattr(row, "voucher_type", "")).strip(),
        "Party": as_text(getattr(row, "customer", "")).strip(),
        "Registration": as_text(getattr(row, "registration", "")).strip(),
        "JC Number": as_text(getattr(row, "job_card", "")).strip(),
        "Job Card Row": _row_id_or_blank(getattr(row, "matched_sheet_row_id", 0)),
        "Labour": labour,
        "Spares": spares,
        "Total": total,
        "Ledger Lines": ledger_lines,
        "Item Lines": items,
        "Status": as_text(getattr(row, "status", "")).strip(),
        "Note": as_text(getattr(row, "note", "")).strip(),
        "Read At": as_text(getattr(row, "read_at", "")).strip(),
    }


def voucher_upsert_key(payload: dict) -> tuple[str, str]:
    """Voucher Number + Branch (trimmed)."""
    number = as_text(payload.get("Voucher Number")).strip()
    branch = as_text(payload.get("Branch")).strip()
    return number, branch
