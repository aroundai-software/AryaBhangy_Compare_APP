"""Labour / spares totals from Tally ledgers and Tracksheet compare."""

from __future__ import annotations

import re

from compare.normalize import as_text, vehicle_cell, vehicle_in_text

MONEY_TOLERANCE = 0.0  # exact L/S match (paise); no ₹1 slack
TOTAL_TOLERANCE = 2.0  # bill total may differ by rounding / Adjust A/C

_VAS_NAME_HINTS = (
    "CHAIN LUB",
    "CHAINLUBE",
    "QUICK DC",
    "INJECTOR",
    "AMC",
    "RSA",
    "PAID SERVICE",
    "EXTENDED WARRANTY",
    "EW ",
    " CANVAS",
    "POLISH",
    "COATING",
)

_SKIP_LEDGERS = (
    "SERVICE-GST",
    "SERVICE GST",
    "ADJUST",
    "ROUND",
)

# Active Tally ledger -> Tracksheet VAS map. Compare loads this from the shared
# list (or the seed defaults) before a run. Unit tests keep the seed defaults.
_active_vas_ledgers = None


def use_vas_ledgers(pairs) -> None:
    """Replace the ledger map Compare uses for this process.

    Pass None to clear the override and fall back to the seed defaults.
    """
    global _active_vas_ledgers
    if pairs is None:
        _active_vas_ledgers = None
        return
    cleaned = []
    seen = set()
    for item in pairs:
        if isinstance(item, dict):
            ledger = str(item.get("ledger_name") or "").strip()
            word = str(item.get("vas_name") or "").strip()
        else:
            ledger = str(item[0] or "").strip()
            word = str(item[1] or "").strip()
        if not ledger or not word:
            continue
        key = re.sub(r"\s+", " ", ledger).lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append((ledger, word))
    _active_vas_ledgers = tuple(cleaned)


def _vas_ledger_pairs():
    if _active_vas_ledgers is not None:
        return _active_vas_ledgers
    from compare.vas_ledgers import DEFAULT_VAS_LEDGERS

    return DEFAULT_VAS_LEDGERS


# These amounts are labour. They are never written to the VAS field.
_LABOUR_ONLY_LEDGERS = (
    "WASHING, CLEANING & POLISHING CHARGES",
    "ACCIDENT REPAIR CHARGES (Body Shop)",
    "PAINTING (Body Shop)",
)

# Staff words. Tally never adds them and never removes them.
_STAFF_VAS = (
    "Mileage Tuning",
    "Silencer Coating (Outside)",
)

# Plain and Outside are different. One side on the card and only the other
# side billed is a review, not a swap.
_VAS_PAIRS = (
    ("Teflon", "Teflon (Outside)"),
    ("Anti-Rust", "Anti-Rust (Outside)"),
)

# Tally's name list splits on a comma. This ledger contains one.
_COMMA_LEDGER = "WASHING, CLEANING & POLISHING CHARGES"


def _amount_text(value) -> str:
    text = as_text(value).replace(",", "").replace(" ", "")
    return text.replace("(-)", "-").replace("(", "-").replace(")", "")


def parse_amount(value) -> float:
    text = _amount_text(value)
    if not text or text == "-":
        return 0.0
    try:
        return abs(float(text))
    except ValueError:
        return 0.0


def signed_amount(value) -> float:
    """Keep a leading minus. Discounts must reduce labour; other totals stay positive via abs."""
    text = _amount_text(value)
    if not text or text == "-":
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def format_money(value: float) -> str:
    if abs(value - round(value)) < 0.005:
        return f"{int(round(value)):,}"
    return f"{value:,.2f}"


def money_matches(track_value, tally_value, tolerance=MONEY_TOLERANCE) -> bool:
    left = round(parse_amount(track_value), 2)
    right = round(parse_amount(tally_value), 2)
    if left == 0 and right == 0:
        return True
    return abs(left - right) <= tolerance


def totals_match(track_total, tally_total, tolerance=TOTAL_TOLERANCE) -> bool:
    """True when full bill totals agree (allows small rounding)."""
    left = round(float(track_total), 2)
    right = round(float(tally_total), 2)
    if left == 0 and right == 0:
        return True
    return abs(left - right) <= tolerance


def track_bill_total(record) -> float:
    """Bill total already stored on the Tracksheet.

    Older rows store Labour and Spares with GST, so their sum is the bill.
    A compare write stores those two before GST and the with-GST figure in
    Bill Amount. Use Bill Amount when it is that larger total.
    """
    labour_spares = parse_amount(getattr(record, "labour", "")) + parse_amount(
        getattr(record, "spares", "")
    )
    bill_amount = round(parse_amount(getattr(record, "amount", "")), 2)
    if _bill_amount_is_with_tax(bill_amount, labour_spares):
        return bill_amount
    if labour_spares > 0:
        return round(labour_spares, 2)
    return bill_amount


def _bill_amount_is_with_tax(bill_amount, labour_spares) -> bool:
    """True when Bill Amount is the with-GST total, not a rounding of Labour+Spares.

    A gap over ₹2 is tax on a normal bill. On a small bill the GST itself can
    be under ₹2 (spares 7.63, total 9), so a gap of about 5% or more counts too.
    """
    if bill_amount <= labour_spares:
        return False
    if bill_amount > labour_spares + TOTAL_TOLERANCE:
        return True
    if labour_spares <= 0:
        return False
    return bill_amount >= round(labour_spares * 1.05, 2)


def tally_bill_total(rows) -> float:
    """Tally bill total: voucher amount (grand/party) when set, else Labour+Spares."""
    total = 0.0
    for record in rows or []:
        voucher_amount = parse_amount(getattr(record, "amount", ""))
        if voucher_amount > 0:
            total += voucher_amount
            continue
        total += parse_amount(getattr(record, "labour", "")) + parse_amount(
            getattr(record, "spares", "")
        )
    return round(total, 2)


# Appended to each stock name in Tally $$FullList so commas inside names
# (e.g. RUBBER, MOUNT) are not treated as item separators.
ITEM_FULLLIST_MARK = "##AB##"

# Legacy FullList has no tags. Fragments with no digits are almost always an
# unfinished stock name head (RUBBER / BULB / NUT, SPECIAL) — rejoin the next
# comma piece. These rare full names have no digits and must NOT rejoin.
_COMPLETE_NO_DIGIT_ITEMS = frozenset(
    {
        "CHAIN LUBRICATION",
        "CHAIN LUBE",
        "CHAINLUBE",
        "RSA",
        "AMC",
        "PAID SERVICE",
        "QUICK DC",
        "EXTENDED WARRANTY",
        "POLISH",
        "COATING",
        "CANVAS",
        "INJECTOR CLEAN",
        "FORK OIL CHANGE",
        "DECARBONISING",
    }
)


def _needs_comma_rejoin(fragment: str) -> bool:
    folded = " ".join(as_text(fragment).upper().split())
    if not folded:
        return True
    if folded in _COMPLETE_NO_DIGIT_ITEMS:
        return False
    # Honda comma-names put the part number after the comma; a piece with no
    # digit is still the name head (e.g. "RUBBER" before "MOUNT 90543…").
    return re.search(r"\d", folded) is None


# Comma stock-item names from the open company. None means the list was not loaded.
_COMMA_ITEM_KEYS = None


def _item_key(name) -> str:
    """Fold a stock name so extra spaces do not hide the same item."""
    return "".join(as_text(name).split()).casefold()


def set_comma_items(names) -> None:
    """Remember stock items whose names contain a comma.

    Pass None when the company list was not loaded. The older digit join is
    used only in that case.
    """
    global _COMMA_ITEM_KEYS
    if names is None:
        _COMMA_ITEM_KEYS = None
        return
    keys = set()
    for name in names:
        if "," not in as_text(name):
            continue
        key = _item_key(name)
        if key:
            keys.add(key)
    _COMMA_ITEM_KEYS = keys


def _item_key_continues(candidate_key) -> bool:
    """True when this text is the start of one longer comma stock item."""
    if not candidate_key or _COMMA_ITEM_KEYS is None:
        return False
    needle = candidate_key + ","
    return any(key.startswith(needle) for key in _COMMA_ITEM_KEYS)


def _split_known_comma_items(parts) -> list:
    """Join comma pieces only when they spell one stock item in the company.

    A longer exact stock name wins. A piece is not joined just because it has
    no part number.
    """
    out = []
    index = 0
    while index < len(parts):
        best = index
        current = parts[index]
        cursor = index
        while cursor + 1 < len(parts):
            candidate = f"{current}, {parts[cursor + 1]}"
            key = _item_key(candidate)
            if key in _COMMA_ITEM_KEYS:
                best = cursor + 1
                current = candidate
                cursor += 1
                continue
            if _item_key_continues(key):
                current = candidate
                cursor += 1
                continue
            break
        if best == index:
            cleaned = " ".join(parts[index].split())
            if cleaned:
                out.append(cleaned)
            index += 1
            continue
        cleaned = " ".join(", ".join(parts[index:best + 1]).split())
        if cleaned:
            out.append(cleaned)
        index = best + 1
    return out


def _split_digit_comma_items(parts) -> list:
    """Older join: a piece with no digit is treated as the start of a name."""
    out = []
    i = 0
    while i < len(parts):
        cur = parts[i].strip()
        while i + 1 < len(parts) and _needs_comma_rejoin(cur):
            i += 1
            nxt = parts[i].strip()
            cur = f"{cur}, {nxt}" if cur else nxt
        cleaned = " ".join(cur.split())
        if cleaned:
            out.append(cleaned)
        i += 1
    return out


def _split_legacy_item_full_list(text: str) -> list:
    """Split untagged Tally FullList on ', ' / ';' without breaking comma names."""
    if ";" in text and "," not in text:
        parts = re.split(r";+", text)
        return [" ".join(part.split()) for part in parts if part.strip()]

    parts = re.split(r",\s+", text)
    if len(parts) <= 1:
        cleaned = " ".join(text.split())
        return [cleaned] if cleaned else []
    if _COMMA_ITEM_KEYS is not None:
        cleaned_parts = [part.strip() for part in parts if part.strip()]
        if len(cleaned_parts) <= 1:
            cleaned = " ".join(text.split())
            return [cleaned] if cleaned else []
        return _split_known_comma_items(cleaned_parts)
    return _split_digit_comma_items(parts)


def split_item_list(value) -> list:
    """Split stock item lists into individual names.

    Priority:
    1. Tagged Tally FullList (``name##AB##, name##AB##``) — commas in names safe
    2. Newlines (stored / joined form)
    3. Legacy untagged FullList / older History: ``, `` with comma-name rejoin
    """
    text = as_text(value)
    if not text:
        return []
    if ITEM_FULLLIST_MARK in text:
        parts = []
        for chunk in text.split(ITEM_FULLLIST_MARK):
            cleaned = " ".join(chunk.strip().strip(",").split())
            if cleaned:
                parts.append(cleaned)
        return parts
    if "\n" in text or "\r" in text:
        chunks = re.split(r"[\r\n]+", text)
        return [" ".join(part.split()) for part in chunks if part.strip()]
    return _split_legacy_item_full_list(text)


def split_name_list(value) -> list:
    """Split Tally FullList name lists (ledgers/VAS).

    Newlines are the stored form. A comma+space list is the Tally FullList.
    Semicolon or pipe splits the list only when there is no comma: a party
    ledger can contain a semicolon (``KL; 42Z 3312``).
    """
    text = as_text(value)
    if not text:
        return []
    if "\n" in text or "\r" in text:
        chunks = re.split(r"[\r\n]+", text)
    elif re.search(r",\s+", text):
        chunks = re.split(r",\s+", text)
    elif ";" in text or "|" in text:
        chunks = re.split(r"[;|]+", text)
    else:
        chunks = [text]
    return _rejoin_comma_ledgers(
        [" ".join(part.split()) for part in chunks if part.strip()]
    )


# A customer title before the comma. The person and the vehicle follow it.
_CUSTOMER_TITLES = frozenset({"DR", "DR.", "FR", "FR.", "FR. DR", "FR.DR", "FR DR"})


def _is_vehicle_only(fragment) -> bool:
    """True when the piece is a registration, with an optional leading dash."""
    text = re.sub(r"^[\s\-–—:.,]+", "", as_text(fragment)).strip()
    plate = vehicle_in_text(text)
    if not plate:
        return False
    compact = re.sub(r"[^A-Z0-9]", "", text.upper())
    return compact == plate


# Ledger masters whose names contain a comma. Filled from the open company.
_COMMA_LEDGER_KEYS = set()


def _comma_key(name) -> str:
    """Fold a ledger name so spacing around a comma does not matter."""
    return re.sub(r"\s*,\s*", ",", _folded_ledger(name))


def set_comma_ledgers(names) -> None:
    """Remember ledger names that contain a comma, from the open company."""
    global _COMMA_LEDGER_KEYS
    keys = set()
    for name in names or []:
        if "," not in as_text(name):
            continue
        key = _comma_key(name)
        if key:
            keys.add(key)
    _COMMA_LEDGER_KEYS = keys


def _align_known_ledgers(pieces, target):
    """Join split pieces that spell a real ledger until the name count matches.

    Returns None when no combination matches. A list that already has one
    name per amount is left untouched by the caller.
    """
    if target < 0:
        return None
    return _align_search(list(pieces), target)


def _align_search(pieces, target):
    if len(pieces) == target:
        return pieces
    if len(pieces) < target or not _COMMA_LEDGER_KEYS:
        return None
    extra = len(pieces) - target
    candidates = []
    for index in range(len(pieces)):
        limit = min(len(pieces) - index, extra + 1)
        for size in range(limit, 1, -1):
            if _comma_key(", ".join(pieces[index:index + size])) in _COMMA_LEDGER_KEYS:
                candidates.append((size, index))
    candidates.sort(key=lambda item: (-item[0], item[1]))
    tried = set()
    for size, index in candidates:
        if (index, size) in tried:
            continue
        tried.add((index, size))
        merged_name = " ".join(", ".join(pieces[index:index + size]).split())
        merged = pieces[:index] + [merged_name] + pieces[index + size:]
        found = _align_search(merged, target)
        if found is not None:
            return found
    return None


def restore_ledger_text(ledgers_text, amounts_text) -> str:
    """Join comma-split ledger names when the open company has that ledger."""
    names = split_name_list(ledgers_text)
    amounts = split_amount_list(amounts_text)
    if len(names) != len(amounts):
        aligned = _align_known_ledgers(names, len(amounts))
        if aligned is not None:
            names = aligned
    return join_name_list(names)


def _continues_one_ledger(left, right) -> bool:
    """True when a comma split one ledger name into these two pieces."""
    joined = _folded_ledger(f"{left}, {right}")
    if joined == _folded_ledger(_COMMA_LEDGER):
        return True
    if vehicle_in_text(left):
        return False
    if _is_vehicle_only(right):
        return True
    return _folded_ledger(left) in _CUSTOMER_TITLES and bool(vehicle_in_text(right))


def _rejoin_comma_ledgers(parts) -> list:
    """Put a comma inside one ledger name back into a single name.

    WASHING, CLEANING & POLISHING CHARGES is one labour ledger. A customer
    name cut in front of the vehicle is one party ledger: the next piece is
    only the vehicle, or the previous piece is a title such as DR or FR and
    the next piece is a person and a vehicle.
    """
    out = []
    index = 0
    while index < len(parts):
        if index + 1 < len(parts) and _continues_one_ledger(parts[index], parts[index + 1]):
            joined = f"{parts[index]}, {parts[index + 1]}"
            out.append(" ".join(joined.split()))
            index += 2
            continue
        out.append(parts[index])
        index += 1
    return out


def split_csv_list(value) -> list:
    """Backward-compatible name splitter (ledger-style)."""
    return split_name_list(value)


def join_name_list(names) -> str:
    """Join stock/ledger display names with newlines (safe for commas in names)."""
    parts = []
    seen = set()
    for name in names or []:
        text = " ".join(as_text(name).split())
        if text and text not in seen:
            seen.add(text)
            parts.append(text)
    return "\n".join(parts)


# Tally FullList amounts may use thousand commas ("1,413.48"). Do not split those
# on every comma — that mis-aligns ledger names and invents wrong Labour/Spares.
_AMOUNT_TOKEN = re.compile(
    r"\(\s*-\s*\d+(?:\.\d+)?\s*\)|"
    r"\s*-\d{1,3}(?:,\d{3})+(?:\.\d+)?|"
    r"\s*-\d+(?:\.\d+)?|"
    r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|"
    r"\d+(?:\.\d+)?"
)


def split_amount_list(value) -> list:
    text = as_text(value)
    if not text:
        return []
    return [match.group(0).strip() for match in _AMOUNT_TOKEN.finditer(text)]


def pair_ledgers(names_text, amounts_text) -> list:
    names = split_csv_list(names_text)
    amounts = split_amount_list(amounts_text)
    pairs = []
    for index, name in enumerate(names):
        amount = parse_amount(amounts[index]) if index < len(amounts) else 0.0
        pairs.append((name, amount))
    return pairs


def party_voucher_total(ledgers_text, amounts_text, party_name="") -> float:
    """Voucher total from the customer ledger.

    A line with a vehicle number is the customer. So is a line whose name is
    the party on the voucher, such as Phone Pay. The returned amount is 0
    when that line is absent or Tally sent 0.
    """
    stated = _stated_party_total(ledgers_text, amounts_text, party_name)
    return 0.0 if stated is None else stated


def _stated_party_total(ledgers_text, amounts_text, party_name="") -> float | None:
    """The customer-line amount, or None when the voucher has no customer line."""
    found = None
    for name, amount in pair_ledgers(ledgers_text, amounts_text):
        if not (_party_line(name) or _is_named_party(name, party_name)):
            continue
        value = round(amount, 2)
        if value > 0:
            return value
        if found is None:
            found = 0.0
    return found


def _folded_ledger(name) -> str:
    folded = " ".join(as_text(name).upper().split())
    return folded.replace("&AMP;", "&")


def _is_gst_line(name) -> bool:
    folded = _folded_ledger(name)
    if "OUTPUT" in folded and ("GST" in folded or "SGST" in folded or "CGST" in folded or "IGST" in folded):
        return True
    if re.search(r"\b(CGST|SGST|IGST)\b", folded):
        return True
    return False


def _is_service_gst_line(name) -> bool:
    folded = _folded_ledger(name)
    return "SERVICE-GST" in folded or "SERVICE GST" in folded


def _is_parts_sales_line(name) -> bool:
    """Parts sales ledger used on claim-parts (and some counter) bills.

    Same role as SERVICE-GST: pre-tax spares, not labour.
    """
    folded = _folded_ledger(name)
    if "GST-SALES-PARTS" in folded or "GST SALES PARTS" in folded:
        return True
    if "SALES-PARTS" in folded or "SALES PARTS" in folded:
        return True
    return False


def _is_round_or_adjust(name) -> bool:
    folded = _folded_ledger(name)
    if "ROUND" in folded:
        return True
    # "CHAIN ADJUSTING" is a labour name. "Adjust A/C" is the rounding line.
    if _comma_key(name) in _COMMA_LEDGER_KEYS:
        return False
    return "ADJUST" in folded


def _is_discount(name) -> bool:
    return "DISCOUNT" in _folded_ledger(name)


def _is_paid_service(name) -> bool:
    return "PAID SERVICE" in _folded_ledger(name)


def _is_labour_charge(name) -> bool:
    folded = _folded_ledger(name)
    if "GST" in folded or "OUTPUT" in folded or "DISCOUNT" in folded:
        return False
    return "LABOUR" in folded or "LABOR" in folded


def _party_line(name) -> bool:
    """Customer ledger when the name contains a vehicle number, any state."""
    return bool(vehicle_in_text(name) or vehicle_cell(name))


def _is_bill_component(name, by_ledger, labour_only) -> bool:
    """Labour, spares, GST, discount, round-off, or a mapped VAS ledger."""
    if _is_service_gst_line(name) or _is_gst_line(name) or _is_round_or_adjust(name):
        return True
    if _is_discount(name) or _is_paid_service(name) or _is_labour_charge(name):
        return True
    folded = _folded_ledger(name)
    return folded in labour_only or folded in by_ledger


def _balancing_customer_index(names, amounts, party_name, by_ledger, labour_only):
    """The one ledger whose amount equals the rest of the bill.

    A customer such as MARTIN K V has no vehicle number and the bill may not
    send a party name. Two ledgers that both balance are left alone.
    """
    magnitudes = [round(abs(amount), 2) for amount in amounts]
    matches = []
    for index, name in enumerate(names):
        if not magnitudes[index]:
            continue
        if _party_line(name) or _is_named_party(name, party_name):
            continue
        if _is_bill_component(name, by_ledger, labour_only):
            continue
        rest = round(sum(magnitudes) - magnitudes[index], 2)
        if magnitudes[index] == rest:
            matches.append(index)
    if len(matches) == 1:
        return matches[0]
    return None


def _is_named_party(name, party_name) -> bool:
    party = _folded_ledger(party_name)
    if not party:
        return False
    if _folded_ledger(name) == party:
        return True
    return "," in party and _comma_key(name) == _comma_key(party_name)


def _ledger_tables():
    by_ledger = {}
    option_by_fold = {}
    for ledger, option in _vas_ledger_pairs():
        by_ledger[_folded_ledger(ledger)] = option
        option_by_fold[_folded_ledger(option)] = option
    staff_by_fold = {_folded_ledger(word): word for word in _STAFF_VAS}
    labour_only = {_folded_ledger(name) for name in _LABOUR_ONLY_LEDGERS}
    return by_ledger, option_by_fold, staff_by_fold, labour_only


def vas_word_for_ledger(name):
    """Column C word for an exact ledger name, or None."""
    by_ledger, _, _, _ = _ledger_tables()
    return by_ledger.get(_folded_ledger(name))


def _option_for_token(token):
    """Return (canonical word, already column-C spelling) or (None, False)."""
    by_ledger, option_by_fold, staff_by_fold, _ = _ledger_tables()
    folded = _folded_ledger(token)
    if folded in option_by_fold:
        return option_by_fold[folded], True
    if folded in staff_by_fold:
        return staff_by_fold[folded], True
    if folded in by_ledger:
        word = by_ledger[folded]
        return word, folded == _folded_ledger(word)
    return None, False


def ledger_fill_parts(ledgers_text, ledamts_text, service_bill=False, party_name="") -> dict:
    """Pre-tax labour and spares, with-tax total, and column C words for one bill.

    Spares are SERVICE-GST / GST-SALES-PARTS before tax. The customer line is
    the total, tax included. Labour is a labour charge, Paid Service, a mapped
    ledger, a Not VAS ledger, or a discount. A nonzero ledger that is not in
    the table is added to labour and is not a VAS word. A ledger with no
    vehicle number is the customer total when its amount equals the rest of
    the bill. A ledger list whose names do not line up with its amounts is
    unreadable and is not guessed.
    """
    del service_bill
    empty = {
        "labour": 0.0,
        "spares": 0.0,
        "total": 0.0,
        "gst": 0.0,
        "vas": [],
        "vas_amounts": {},
        "unknown": [],
        "unreadable": False,
    }
    names = split_name_list(ledgers_text)
    amounts = split_amount_list(ledamts_text)
    if len(names) != len(amounts):
        aligned = _align_known_ledgers(names, len(amounts))
        if aligned is not None:
            names = aligned
    if len(names) != len(amounts):
        empty["unreadable"] = True
        return empty

    by_ledger, _, _, labour_only = _ledger_tables()
    signed = [signed_amount(amount_text) for amount_text in amounts]
    customer_index = _balancing_customer_index(
        names, signed, party_name, by_ledger, labour_only
    )
    labour = 0.0
    spares = 0.0
    total = 0.0
    gst = 0.0
    vas_amounts = {}
    vas_order = []

    for index, (name, amount) in enumerate(zip(names, signed)):
        if index == customer_index:
            if amount:
                total = max(total, abs(amount))
            continue
        if _is_service_gst_line(name) or _is_parts_sales_line(name):
            if amount:
                spares += abs(amount)
            continue
        if _party_line(name) or _is_named_party(name, party_name):
            if amount:
                total = max(total, abs(amount))
            continue
        if _is_gst_line(name) or _is_round_or_adjust(name):
            if _is_gst_line(name) and amount:
                gst += abs(amount)
            continue
        if _is_discount(name):
            # Tally shows (-)68 and often sends 68. Either sign comes off labour.
            labour -= abs(amount)
            continue
        if _is_paid_service(name) or _is_labour_charge(name):
            labour += amount
            continue
        folded = _folded_ledger(name)
        if folded in labour_only:
            labour += amount
            continue
        if folded in by_ledger:
            word = by_ledger[folded]
            labour += amount
            vas_amounts[word] = vas_amounts.get(word, 0.0) + amount
            if word not in vas_order:
                vas_order.append(word)
            continue
        if not amount:
            continue
        labour += amount

    if not total:
        total = party_voucher_total(ledgers_text, ledamts_text, party_name)
    vas_names = [
        word for word in vas_order if round(vas_amounts.get(word, 0.0), 2) > 0
    ]
    return {
        "labour": round(labour, 2),
        "spares": round(spares, 2),
        "total": round(total, 2),
        "gst": round(gst, 2),
        "vas": vas_names,
        "vas_amounts": {word: round(value, 2) for word, value in vas_amounts.items()},
        "unknown": [],
        "unreadable": False,
    }


def apply_claim_parts_bucket(parts: dict, ledgers_text) -> dict:
    """On Claim Bill-Parts, put pre-tax charge in Spares when it is not labour.

    GST-SALES-PARTS is already spares. This covers other sales/charge ledgers
    that would otherwise land in Labour because voucher type is ignored in the
    main split. Explicit labour / Paid Service lines stay in Labour.
    """
    if not parts or parts.get("unreadable"):
        return parts
    labour = float(parts.get("labour") or 0)
    spares = float(parts.get("spares") or 0)
    if spares or not labour:
        return parts
    labour_only = _ledger_tables()[3]
    for name in split_name_list(ledgers_text):
        if _is_labour_charge(name) or _is_paid_service(name):
            return parts
        if _folded_ledger(name) in labour_only:
            return parts
    out = dict(parts)
    out["spares"] = round(labour, 2)
    out["labour"] = 0.0
    return out


def is_vas_name(name: str) -> bool:
    folded = " ".join(as_text(name).upper().split())
    if not folded:
        return False
    return any(hint in folded for hint in _VAS_NAME_HINTS)


def is_labour_ledger(name: str) -> bool:
    folded = " ".join(as_text(name).upper().split())
    if "LABOUR" in folded or "LABOR" in folded:
        return True
    if "OUTPUT-" in folded and "LABOUR" in folded:
        return True
    return False


def is_parts_gst_ledger(name: str) -> bool:
    folded = " ".join(as_text(name).upper().split())
    if "OUTPUT-" not in folded:
        return False
    if "LABOUR" in folded or "LABOR" in folded:
        return False
    return "SGST" in folded or "CGST" in folded or "IGST" in folded


def is_party_or_sales(name: str) -> bool:
    folded = " ".join(as_text(name).upper().split())
    if not folded:
        return True
    if any(skip in folded for skip in _SKIP_LEDGERS):
        return True
    # Party lines usually contain a vehicle number, any state.
    if _party_line(name):
        return True
    return False


def _is_display_noise_ledger(name) -> bool:
    """CGST / SGST / ROUNDOFF / sales ledgers — hidden on Excel and Baserow lines."""
    return (
        _is_gst_line(name)
        or _is_service_gst_line(name)
        or _is_parts_sales_line(name)
        or _is_round_or_adjust(name)
    )


def voucher_customer_and_ledgers(ledgers_text, party_name="") -> tuple[str, str]:
    """Split Tally ledgers for the Excel Vouchers sheet.

    Customer name is the party line (e.g. ``YADHU - KL 24U 3793``).
    Ledger Lines keep the real bill ledgers and drop CGST / SGST / ROUNDOFF,
    SERVICE-GST / GST-SALES-PARTS (sales ledgers), and Output-/Adjust noise.
    """
    customer = ""
    kept = []
    for name in split_name_list(ledgers_text):
        text = as_text(name).strip()
        if not text:
            continue
        if _is_display_noise_ledger(text):
            continue
        if _party_line(text):
            if not customer:
                customer = text
            continue
        kept.append(text)
    if not customer:
        customer = as_text(party_name).strip()
    return customer, ", ".join(kept)


def voucher_ledger_lines(ledgers_text, ledamts_text, party_name="") -> str:
    """Baserow Ledger Lines: one ``name | amount`` per line.

    Same noise filter as Excel (tax / round-off / sales ledgers / party line).
    Amounts come from the paired Tally ledamts list.
    """
    customer = ""
    lines = []
    for name, amount in pair_ledgers(ledgers_text, ledamts_text):
        text = as_text(name).strip()
        if not text:
            continue
        if _is_display_noise_ledger(text):
            continue
        if _party_line(text):
            if not customer:
                customer = text
            continue
        if _is_named_party(text, party_name) and not customer:
            # Insurer / party without a vehicle stays out of ledger lines.
            customer = text
            continue
        amt = format_money(abs(amount)) if amount else "0"
        lines.append(f"{text} | {amt}")
    return "\n".join(lines)


def classify_voucher(items_text, ledgers_text, ledamts_text, party_name="") -> dict:
    """Split one Tally voucher into items, VAS names, labour and spares totals.

    Spares = inventory/service-gst stock total + parts GST ledgers (not x1.18).
    Labour = labour/labor charge ledgers + labour GST ledgers.
    VAS names = only matching **ledger** lines (Paid Service, AMC, …).
    Stock item names stay in ITEMS even if they contain VAS-like words
    (e.g. ``INJECTOR ASSY,FUEL …`` must not become VAS).
    """
    item_names = split_item_list(items_text)
    pairs = pair_ledgers(ledgers_text, ledamts_text)

    labour = 0.0
    spares = 0.0
    stock_total = 0.0
    vas_names = []

    for name, amount in pairs:
        folded = " ".join(name.upper().split())
        if _is_discount(name):
            labour -= abs(amount)
            continue
        if is_labour_ledger(name):
            labour += amount
            continue
        if is_parts_gst_ledger(name):
            spares += amount
            continue
        if folded.startswith("SERVICE-GST") or folded == "SERVICE GST":
            stock_total = max(stock_total, amount)
            continue
        word = vas_word_for_ledger(name)
        if word and not is_party_or_sales(name):
            if amount > 0 and word not in vas_names:
                vas_names.append(word)
            labour += amount
            continue
        if _folded_ledger(name) in _ledger_tables()[3]:
            labour += amount
            continue
        if is_vas_name(name) and not is_party_or_sales(name):
            # Hint-only names stay in this fallback labour figure.
            # They are not VAS options, so the name is not shown.
            labour += amount
            continue
        # other ledgers ignored for money (party, adjust, sales)

    if stock_total:
        spares += stock_total
    else:
        # fallback: no SERVICE-GST line — cannot reliably sum broken item amounts
        pass

    classified_total = round(labour + spares, 2)
    stated = _stated_party_total(ledgers_text, ledamts_text, party_name)
    if stated is not None and stated > 0:
        grand = stated
    elif classified_total > 0:
        grand = classified_total
    else:
        grand = stated or 0.0
    if grand:
        grand_text = format_money(grand)
    elif stated == 0:
        grand_text = "0"
    else:
        grand_text = ""
    return {
        "items": join_name_list(item_names),
        "vas": ", ".join(vas_names),
        "labour": format_money(labour) if labour else "",
        "spares": format_money(spares) if spares else "",
        "labour_value": labour,
        "spares_value": spares,
        "grand_total": grand_text,
        "grand_total_value": grand,
    }


def decide_vas(card_vas, billed_words) -> dict:
    """Decide the VAS text for one job card.

    The card is kept. A billed column C word that is missing is added.
    Mileage Tuning and Silencer Coating (Outside) stay as the staff entered
    them. A column C word with no billed ledger is kept and flagged. Plain
    and Outside are not swapped. A card word the field will reject is named
    and left out of the text that would be written.
    """
    _, _, staff_by_fold, _ = _ledger_tables()
    staff = set(staff_by_fold.values())
    billed = []
    for word in billed_words or []:
        option, _canonical = _option_for_token(word)
        if option and option not in staff and option not in billed:
            billed.append(option)
    billed_set = set(billed)

    presence = []
    rejected = []
    spelling_ok = True
    for token in split_name_list(card_vas):
        option, canonical = _option_for_token(token)
        if option is None:
            rejected.append(token)
            spelling_ok = False
            continue
        if not canonical:
            spelling_ok = False
        if option not in presence:
            presence.append(option)
    presence_set = set(presence)

    conflicts = []
    held = set()
    blocked_add = set()
    for left, right in _VAS_PAIRS:
        card_left = left in presence_set
        card_right = right in presence_set
        bill_left = left in billed_set
        bill_right = right in billed_set
        if card_left and not card_right and bill_right and not bill_left:
            blocked_add.add(right)
            held.add(left)
            conflicts.append(
                f"The Tracksheet has {left} and Tally has only {right}. "
                "The words were not swapped."
            )
        elif card_right and not card_left and bill_left and not bill_right:
            blocked_add.add(left)
            held.add(right)
            conflicts.append(
                f"The Tracksheet has {right} and Tally has only {left}. "
                "The words were not swapped."
            )

    removal = [
        word
        for word in presence
        if word not in staff and word not in billed_set and word not in held
    ]
    added = [word for word in billed if word not in presence_set and word not in blocked_add]
    proposed = []
    for word in presence:
        if word not in proposed:
            proposed.append(word)
    for word in added:
        if word not in proposed:
            proposed.append(word)
    return {
        "proposed": proposed,
        "added": added,
        "removal": removal,
        "conflicts": conflicts,
        "rejected": rejected,
        "spelling_ok": spelling_ok,
        "card_words": presence,
    }


def merge_kept_vas(sheet_vas, compare_vas) -> str:
    """Keep the Tracksheet words and add compare words that are not already there.

    A known alias, such as AMC(SERVICE) for AMC, counts as already present.
    An empty compare list leaves the Tracksheet text unchanged.
    """
    sheet_tokens = split_name_list(sheet_vas)
    seen_options = set()
    seen_raw = set()
    for token in sheet_tokens:
        option, _canonical = _option_for_token(token)
        if option:
            seen_options.add(option)
        seen_raw.add(_folded_ledger(token))
    kept = list(sheet_tokens)
    for token in split_name_list(compare_vas):
        option, _canonical = _option_for_token(token)
        if option and option in seen_options:
            continue
        if _folded_ledger(token) in seen_raw:
            continue
        kept.append(token)
        if option:
            seen_options.add(option)
        seen_raw.add(_folded_ledger(token))
    return ", ".join(kept)




def vas_text_matches(card_vas, decision) -> bool:
    """True when the card already holds the decided words in column C spelling."""
    if (
        decision["added"]
        or decision["removal"]
        or decision["conflicts"]
        or decision["rejected"]
        or not decision["spelling_ok"]
    ):
        return False
    return set(decision["proposed"]) == set(decision["card_words"])


def _vas_compare_key(part) -> str:
    """Fold a VAS token to the key used for missing/extra checks."""
    word, _ = _option_for_token(part)
    if word:
        return _folded_ledger(word)
    folded = " ".join(as_text(part).upper().split())
    if not folded:
        return ""
    # light normalisation for Chain Lube / CHAIN LUBRICATION
    return folded.replace("CHAIN LUBRICATION", "CHAIN LUBE").replace("CHAINLUBE", "CHAIN LUBE")


def vas_keys(value) -> set:
    keys = set()
    for part in split_csv_list(value):
        key = _vas_compare_key(part)
        if key:
            keys.add(key)
    return keys


def vas_missing(track_vas, tally_vas) -> list:
    track = vas_keys(track_vas)
    missing = []
    for part in split_csv_list(tally_vas):
        key = _vas_compare_key(part)
        if key and key not in track and part not in missing:
            missing.append(part)
    return missing


def vas_extra(track_vas, tally_vas) -> list:
    tally = vas_keys(tally_vas)
    extras = []
    for part in split_csv_list(track_vas):
        key = _vas_compare_key(part)
        if key and key not in tally and part not in extras:
            extras.append(part)
    return extras
