from collections import defaultdict
from dataclasses import replace
from datetime import date, datetime, timedelta

from compare.money import (
    apply_claim_parts_bucket,
    decide_vas,
    format_money,
    join_name_list,
    ledger_fill_parts,
    money_matches,
    parse_amount,
    split_item_list,
    split_name_list,
    voucher_customer_and_ledgers,
    voucher_ledger_lines,
    tally_bill_total,
    track_bill_total,
    vas_text_matches,
)
from compare.normalize import (
    bill_compare_key,
    claim_identity,
    customer_in_narration,
    format_date,
    is_claim_bill,
    is_claim_bill_parts,
    is_left_out_sale,
    is_service_bill,
    job_card,
    loose_plate,
    matches_only_identical,
    same_customer,
    vehicle_in_narration,
    vehicle_key,
)
from compare.records import CompareResult, Outcome, VoucherRow

ADDED = "Added to track"
REMOVED = "Removed from tracksheet"
CHECK = "Check manually"
KEEP = "No change"
MATCHED = "Matched"
NO_JOB_CARD = "No job card"
# A VAS already on the card is removed only when every joined bill is on or after this day.
VAS_REMOVE_FROM = date(2026, 12, 20)
# Labour + Spares + GST may miss the Total by this many rupees. A wider gap is held.
AMOUNT_GAP_LIMIT = 5.0
NEAR_MATCH_DAYS = 45
CARD_AFTER_DAYS = 7
SERVICE_AFTER_DAYS = 10

BOTH_MATCH = "Both match"
ONE_MATCH = "Only one match"
NOT_MATCHING = "Not matching"


def _key(record):
    return (record.financial_year, record.job_card, record.vehicle)


def _join(values):
    seen = []
    for value in values:
        text = (value or "").strip()
        if text and text not in seen:
            seen.append(text)
    return " and ".join(seen)


def _bills(records):
    pairs = []
    seen = set()
    for record in records:
        if not record.bill or record.bill in seen:
            continue
        seen.add(record.bill)
        pairs.append(record.bill)
    return "; ".join(pairs)


def _last4_bills(records):
    """Tracksheet-style Bill # (last 4) from Tally voucher numbers."""
    pairs = []
    seen = set()
    for record in records:
        key = bill_compare_key(record.bill)
        if not key or key in seen:
            continue
        seen.add(key)
        pairs.append(key)
    return "; ".join(pairs)


def _bill_set(records):
    keys = set()
    for record in records:
        key = bill_compare_key(record.bill)
        if key:
            keys.add(key)
    return keys


def _set_category(outcome, category):
    outcome.category = category
    return outcome


def _incomplete_card_reason(record):
    """Name the blank field. A shown job card is not described as missing."""
    if record.job_card and not record.vehicle:
        return f"Job Card {record.job_card} has no vehicle number. Nothing was changed."
    if record.vehicle and not record.job_card:
        return f"Vehicle {record.vehicle} has no job card number. Nothing was changed."
    return "This row has no job card number and no vehicle number. Nothing was changed."


def _stamp_sheet(outcome, track_rows):
    """Keep the amounts and bill already stored on the Tracksheet.

    Fill display overwrites labour, spares, total, and Bill # with the Tally
    values that Write will save. These fields stay the sheet's own values.
    """
    rows = list(track_rows or [])
    outcome.sheet_bill = _bills(rows)
    outcome.sheet_labour = _join(row.labour for row in rows if row.labour)
    outcome.sheet_spares = _join(row.spares for row in rows if row.spares)
    outcome.sheet_vas = _join(row.vas for row in rows if row.vas)
    outcome.sheet_when = _join(format_date(row.on) for row in rows if row.on)
    totals = []
    for row in rows:
        total = track_bill_total(row)
        if not total:
            continue
        text = format_money(total)
        if text and text not in totals:
            totals.append(text)
    outcome.sheet_total = "; ".join(totals)
    for row in rows:
        if row.sheet_row_id:
            outcome.sheet_row_id = row.sheet_row_id
            break
    return outcome


def _stamp_tally(outcome, tally_rows):
    """Bill date and voucher amounts, before a ledger fill replaces them."""
    rows = list(tally_rows or [])
    if not rows:
        return outcome
    outcome.tally_when = _join(format_date(row.on) for row in rows if row.on)
    labour, spares, vas = _tally_money(rows)
    outcome.tally_labour = labour
    outcome.tally_spares = spares
    outcome.tally_vas = vas
    total = tally_bill_total(rows)
    outcome.tally_total = format_money(total) if total else ""
    return outcome


def _copy_job_fields(outcome, records):
    ordered = sorted(
        records,
        key=lambda record: (0 if record.source == "tracksheet" else 1, record.on is None, record.on or date.min, record.row_number),
    )
    if not ordered:
        return outcome
    primary = ordered[0]
    for record in ordered:
        if record.source == "tracksheet":
            primary = record
            break
    outcome.phone = primary.phone or _join(r.phone for r in ordered)
    outcome.model = primary.model or _join(r.model for r in ordered)
    outcome.booking = primary.booking or _join(r.booking for r in ordered)
    outcome.technician = primary.technician or _join(r.technician for r in ordered)
    outcome.labour = primary.labour or _join(r.labour for r in ordered)
    outcome.spares = primary.spares or _join(r.spares for r in ordered)
    outcome.vas = primary.vas or _join(r.vas for r in ordered)
    outcome.payment = primary.payment or _join(r.payment for r in ordered)
    # Items come from Tally bill stock lines when present (newline-safe join).
    tally_items = []
    for record in ordered:
        if record.source == "tally" and record.items:
            tally_items.extend(split_item_list(record.items))
    if tally_items:
        outcome.items = join_name_list(tally_items)
    else:
        other_items = []
        for record in ordered:
            if record.items:
                other_items.extend(split_item_list(record.items))
        outcome.items = join_name_list(other_items)
    if not outcome.status:
        outcome.status = primary.status or _join(r.status for r in ordered)
    if primary.source == "tracksheet" and primary.sheet_row_id:
        outcome.sheet_row_id = primary.sheet_row_id
    return outcome


def _describe(records):
    ordered = sorted(records, key=lambda record: (record.on is None, record.on or date.min, record.row_number))
    outcome = Outcome(
        mark="",
        reason="",
        job_card=_join(record.job_card for record in ordered),
        vehicle=_join(record.vehicle for record in ordered),
        customer=_join(record.customer for record in ordered),
        when=_join(format_date(record.on) for record in ordered),
        branch=_join(record.branch for record in ordered),
        adviser=_join(record.adviser for record in ordered),
        status=_join(record.status for record in ordered),
        service=_join(record.service or record.voucher_type for record in ordered),
        amount=_join(record.amount for record in ordered if record.amount and record.amount != "0"),
    )
    return _copy_job_fields(outcome, ordered)


def _span(records):
    dates = sorted(record.on for record in records if record.on)
    if not dates:
        return "", ""
    return format_date(dates[0]), format_date(dates[-1])


def _tally_money(rows):
    labour = _join(r.labour for r in rows if r.labour)
    spares = _join(r.spares for r in rows if r.spares)
    vas = _join(r.vas for r in rows if r.vas)
    return labour, spares, vas


def _tally_items(rows):
    names = []
    for record in rows:
        if record.items:
            names.extend(split_item_list(record.items))
    return join_name_list(names)


def _vas_from_all_jc_bills(tally_by_jc, job_card):
    rows = tally_by_jc.get(job_card, [])
    return _join(r.vas for r in rows if r.vas)


def _has_ledger_lines(record):
    return bool((getattr(record, "ledgers", "") or "").strip() or (getattr(record, "ledamts", "") or "").strip())


def _job_card_date(cards, delivery):
    """Opening date of the visit this Hirise bill belongs to.

    When the same job card has more than one date, the latest date on or
    before the Hirise bill is the visit that was open for that bill.
    """
    dated = sorted({row.on for row in cards if row.on})
    if not dated:
        return None
    if delivery:
        opened = [day for day in dated if day <= delivery]
        if opened:
            return opened[-1]
    return dated[0]


def _covers_service_bill(bill_on, card_on, delivery_on):
    """True when the service bill falls from the job card date through 10 days after the Hirise bill."""
    if not bill_on or not card_on or not delivery_on:
        return False
    last = delivery_on + timedelta(days=SERVICE_AFTER_DAYS)
    if card_on > last:
        return False
    return card_on <= bill_on <= last


def _service_matches(bill, hirise_rows, card_groups, placement=None):
    """Hirise bills this service bill belongs with.

    A job card on the service bill wins. Otherwise the same vehicle, and the
    service bill's date falls on the Hirise bill's day or between the job card
    date and 10 days after the Hirise bill.
    """
    placement = placement or {}

    def job_key(row):
        return placement.get(id(row), _key(row))

    if bill.job_card:
        rows = [
            row
            for row in hirise_rows
            if row.job_card == bill.job_card and (not bill.vehicle or row.vehicle == bill.vehicle)
        ]
        if rows:
            return rows
    if not bill.vehicle or not bill.on:
        return []
    by_job = defaultdict(list)
    for row in hirise_rows:
        if row.vehicle == bill.vehicle and row.job_card:
            by_job[job_key(row)].append(row)
    matched = []
    for key, rows in by_job.items():
        if any(row.on == bill.on for row in rows):
            matched.extend(rows)
            continue
        delivery = max((row.on for row in rows if row.on), default=None)
        card_on = _job_card_date(card_groups.get(key, []), delivery)
        if _covers_service_bill(bill.on, card_on, delivery):
            matched.extend(rows)
    return matched


def link_service_bills(tally_groups, service_bills, card_groups=None):
    """Attach each service bill to one Hirise job, or mark the match ambiguous.

    Returns (attached, ambiguous_keys, unassigned, notes).
    attached maps (year, job card, vehicle) to service-bill records.
    card_groups holds the Tracksheet dates for each job, including cards read
    only so a job card opened before the compare range can still set the window.
    """
    card_groups = card_groups or {}
    placement = {}
    hirise_rows = []
    for key, rows in tally_groups.items():
        for row in rows:
            placement[id(row)] = key
            hirise_rows.append(row)
    attached = defaultdict(list)
    ambiguous = set()
    unassigned = []
    notes = {}
    for bill in service_bills:
        matches = _service_matches(bill, hirise_rows, card_groups, placement)
        jobs = []
        seen = set()
        for row in matches:
            key = placement.get(id(row), _key(row))
            if key[1] and key[2] and key not in seen:
                seen.add(key)
                jobs.append(key)
        if len(jobs) == 1:
            attached[jobs[0]].append(bill)
            if any(row.on == bill.on for row in matches):
                notes[id(bill)] = "Service bill joined to the Hirise job on this day"
            else:
                notes[id(bill)] = (
                    "Service bill joined to the Hirise job. Its date is between "
                    "the job card date and 10 days after the Hirise bill"
                )
        elif len(jobs) > 1:
            ambiguous.update(jobs)
            notes[id(bill)] = (
                "Service bill not joined: more than one Hirise job for this vehicle covers this date"
            )
        else:
            unassigned.append(bill)
            notes[id(bill)] = (
                "Service bill not joined: no Hirise job covers this date"
            )
    return attached, ambiguous, unassigned, notes


def combine_fill(hirise_rows, service_rows):
    """Sum pre-tax labour and spares and the with-tax total. None without ledger lines."""
    rows = [(row, False) for row in hirise_rows or []] + [(row, True) for row in service_rows or []]
    if not any(_has_ledger_lines(row) for row, _service in rows):
        return None
    labour = 0.0
    spares = 0.0
    total = 0.0
    gst = 0.0
    ledger_total = 0.0
    vas_amounts = {}
    vas_order = []
    unknown_amounts = {}
    unknown_order = []
    unreadable = False
    for row, service in rows:
        if not _has_ledger_lines(row):
            if service:
                total += parse_amount(row.amount)
            continue
        parts = ledger_fill_parts(
            row.ledgers,
            row.ledamts,
            service_bill=service,
            party_name=row.customer,
        )
        if parts["unreadable"]:
            unreadable = True
            continue
        labour += parts["labour"]
        spares += parts["spares"]
        gst += parts.get("gst") or 0.0
        bill_total = parts["total"] or parse_amount(row.amount)
        total += bill_total
        ledger_total += bill_total
        for word, amount in parts["vas_amounts"].items():
            vas_amounts[word] = vas_amounts.get(word, 0.0) + amount
            if word not in vas_order:
                vas_order.append(word)
        for item in parts["unknown"]:
            key = item["name"].upper()
            if key not in unknown_amounts:
                unknown_order.append(item["name"])
            unknown_amounts[key] = unknown_amounts.get(key, 0.0) + item["amount"]
    if unreadable:
        return {
            "labour": 0.0,
            "spares": 0.0,
            "total": 0.0,
            "gst": 0.0,
            "ledger_total": 0.0,
            "vas": [],
            "unknown": [],
            "unreadable": True,
        }
    return {
        "labour": round(labour, 2),
        "spares": round(spares, 2),
        "total": round(total, 2),
        "gst": round(gst, 2),
        "ledger_total": round(ledger_total, 2),
        "vas": [word for word in vas_order if round(vas_amounts.get(word, 0.0), 2) > 0],
        "unknown": [
            {"name": name, "amount": round(unknown_amounts[name.upper()], 2)}
            for name in unknown_order
            if round(unknown_amounts[name.upper()], 2) != 0
        ],
        "unreadable": False,
    }


_FILL_NOTE = (
    "Labour and spares are before GST. Nothing is written until you press Write."
)
_AMBIGUOUS_NOTE = (
    "A service bill was left out because more than one Hirise job for this vehicle "
    "covers that date, from the job card date through 10 days after the Hirise bill. "
    "Please check which job it belongs to."
)


def _apply_fill_display(outcome, fill, hirise_rows, ambiguous):
    """Show the Tally fill in the columns the app would otherwise copy from Tracksheet."""
    if ambiguous:
        outcome.mark = CHECK
        outcome.category = ONE_MATCH
        if _AMBIGUOUS_NOTE not in (outcome.reason or ""):
            outcome.reason = ((outcome.reason or "").rstrip() + " " + _AMBIGUOUS_NOTE).strip()
    if not fill:
        return outcome
    last4 = _last4_bills(hirise_rows)
    if last4:
        outcome.track_bill = last4
    outcome.labour = format_money(fill["labour"]) if fill["labour"] else ""
    outcome.spares = format_money(fill["spares"]) if fill["spares"] else ""
    if fill["total"]:
        outcome.amount = format_money(fill["total"])
    outcome.vas = ", ".join(fill["vas"])
    outcome.tally_labour = outcome.labour
    outcome.tally_spares = outcome.spares
    billed = fill.get("billed_vas", fill["vas"])
    outcome.tally_vas = ", ".join(billed)
    if fill["total"]:
        outcome.tally_total = outcome.amount
    if outcome.mark != KEEP and not _ledger_write_off(outcome.reason):
        if _FILL_NOTE not in (outcome.reason or ""):
            outcome.reason = ((outcome.reason or "").rstrip() + " " + _FILL_NOTE).strip()
    return outcome


def _fill_amount_gap(fill):
    """Rupees by which Labour + Spares + GST misses the Total.

    None when the ledger list was not read. GST is the tax lines on the bill.
    A service amount with no ledger lines is not part of this sum.
    """
    if not fill or fill.get("unreadable"):
        return None
    total = round(float(fill.get("ledger_total") if "ledger_total" in fill else fill.get("total") or 0), 2)
    if not total:
        return None
    added = round(
        float(fill.get("labour") or 0)
        + float(fill.get("spares") or 0)
        + float(fill.get("gst") or 0),
        2,
    )
    return round(abs(added - total), 2)


def _hold_for_amount_gap(outcome, fill):
    """Hold a card on Check manually when the Tally bill does not add up.

    Write all does not take it. A gap of ₹5 or less can be rounding.
    """
    gap = _fill_amount_gap(fill)
    if gap is None or gap <= AMOUNT_GAP_LIMIT:
        return outcome
    if outcome.mark not in (ADDED, KEEP, CHECK):
        return outcome
    sentence = (
        f"Labour, spares, and GST differ from the total by ₹{format_money(gap)}. "
        "The totals differ. Nothing was written."
    )
    if outcome.mark in (ADDED, KEEP):
        outcome.mark = CHECK
        outcome.allow_bulk_write = False
        outcome.reason = sentence
        return outcome
    outcome.allow_bulk_write = False
    reason = outcome.reason or ""
    reason = reason.replace(
        "Bill #, Labour, Spares, Total, and VAS are ready to write. The Tracksheet vehicle stays.",
        "Nothing was written.",
    )
    if sentence not in reason:
        outcome.reason = (reason.rstrip() + " " + sentence).strip()
    return outcome


def _ledger_write_off(reason) -> bool:
    text = (reason or "").lower()
    return (
        "not in the ledger list" in text
        or "ledger list could not be read" in text
        or "not a vas option" in text
    )


def _billed_vas_words(fill, tally_vas) -> list:
    """Column C words billed on the job. Raw Tally text is used when ledgers are missing."""
    if fill and not fill.get("unreadable"):
        return list(fill.get("vas") or [])
    words = []
    for token in split_name_list(tally_vas):
        decision = decide_vas("", [token])
        for word in decision["proposed"]:
            if word not in words:
                words.append(word)
    return words


def _blocked_vas_reason(fill, _decision) -> str:
    """A list that cannot be read stays on Check.

    A Tracksheet word the field does not accept is left out of the compare VAS.
    That row is Add to track when the VAS text differs, and Write stores the
    compare VAS, clearing the field when the compare VAS is empty.
    """
    sentences = []
    if fill and fill.get("unreadable"):
        sentences.append("The ledger list could not be read.")
    for item in (fill or {}).get("unknown") or []:
        sentences.append(
            f"{item['name']} {format_money(item['amount'])} is not in the ledger list. "
            "It was left out of labour."
        )
    return " ".join(sentences)


def _vas_may_remove(bills):
    """True when every joined bill is dated 20 Dec 2026 or later.

    A missing date stays on the add-only side, so a VAS is not taken off.
    """
    rows = list(bills or [])
    if not rows:
        return False
    dated = [row.on for row in rows if row.on]
    if len(dated) != len(rows):
        return False
    return all(day >= VAS_REMOVE_FROM for day in dated)


def _vas_for_bill_dates(decision, bills):
    """Keep a card VAS when any joined bill is before 20 Dec 2026.

    On or after that day, a VAS with no ledger is dropped from the text Write saves.
    Staff words and plain/Outside pairs are already left out of the removal list.
    """
    decided = dict(decision)
    if _vas_may_remove(bills):
        removable = set(decided.get("removal") or [])
        decided["proposed"] = [word for word in decided["proposed"] if word not in removable]
        decided["hold_removals"] = False
    else:
        decided["removal"] = []
        decided["hold_removals"] = False
    return decided


def _review_vas_reason(decision) -> str:
    sentences = list(decision["conflicts"])
    if decision.get("hold_removals", True):
        for word in decision["removal"]:
            sentences.append(
                f"{word} is on the Tracksheet and no bill carries its ledger. "
                "It was kept for review."
            )
    return " ".join(sentences)


def _money_differences(
    bills_same, labour_same, spares_same, total_same, vas_same=True
) -> list:
    """Fields Write saves. Items stay on screen and do not change the mark."""
    differ = []
    if not bills_same:
        differ.append("Bill #")
    if not labour_same:
        differ.append("Labour")
    if not spares_same:
        differ.append("Spares")
    if not total_same:
        differ.append("Total")
    if not vas_same:
        differ.append("VAS")
    return differ


def _money_is_stated(value):
    """True when the field is a number, including 0. A blank field was not sent."""
    text = (value or "").replace(",", "").replace(" ", "").replace("₹", "")
    return text not in ("", "-")


def _is_zero_bill(record):
    """A Tally voucher whose labour, spares, and total are all written as 0.

    A blank amount is left alone. Older rows and tests omit money when they
    are about something else. A ₹0 bill states 0.
    """
    if not any(_money_is_stated(value) for value in (record.amount, record.labour, record.spares)):
        return False
    return (
        parse_amount(record.amount) == 0
        and parse_amount(record.labour) == 0
        and parse_amount(record.spares) == 0
    )


def _zero_bill_outcome(bill):
    number = bill.bill or "This bill"
    outcome = Outcome(
        mark=CHECK,
        reason=f"Zero bill. {number} has no amount. Nothing was written.",
        job_card=bill.job_card,
        vehicle=bill.vehicle,
        customer=bill.customer,
        when=format_date(bill.on),
        branch=bill.branch,
        tally_bills=bill.bill,
        service=bill.voucher_type or "Hirise Invoice Service",
        items=bill.items,
    )
    _stamp_tally(outcome, [bill])
    outcome.mark = CHECK
    outcome.category = ONE_MATCH
    return outcome


def _unassigned_service_outcome(bill):
    fill = combine_fill([], [bill])
    outcome = Outcome(
        mark=CHECK,
        reason=(
            f"Service bill {bill.bill or '—'} on {format_date(bill.on)} for "
            f"{bill.vehicle or bill.customer or 'this customer'} could not be joined to one job. "
            "A service bill joins a job when its date falls between the job card date "
            "and 10 days after the Hirise bill. "
            "Nothing was written."
        ),
        vehicle=bill.vehicle,
        customer=bill.customer,
        when=format_date(bill.on),
        branch=bill.branch,
        tally_bills=bill.bill,
        service=bill.voucher_type or "SERVICE BILL -GST",
        amount=bill.amount,
    )
    _stamp_tally(outcome, [bill])
    _apply_fill_display(outcome, fill, [], False)
    outcome.mark = CHECK
    outcome.category = ONE_MATCH
    return outcome


def _read_stamp(moment=None):
    """Local date and time the compare finished. The same stamp goes on every bill."""
    moment = moment or datetime.now().replace(second=0, microsecond=0)
    return moment.strftime("%d %b %Y %H:%M")


def _sheet_row_id_of(track_row) -> int:
    try:
        return int(getattr(track_row, "sheet_row_id", 0) or 0)
    except (TypeError, ValueError):
        return 0


def _link_bills(links, bills, status, job_card_row, matched_sheet_row_id=0):
    """Remember the strongest status for a bill. Matched wins over Check, then No job card.

    ``job_card_row`` is the JC number for Excel/UI. ``matched_sheet_row_id`` is the
    Baserow Job Cards row id for Tally Vouchers table 880.
    """
    rank = {NO_JOB_CARD: 1, CHECK: 2, MATCHED: 3}.get(status, 1)
    row = "" if status == NO_JOB_CARD else (job_card_row or "")
    try:
        sheet_id = 0 if status == NO_JOB_CARD else int(matched_sheet_row_id or 0)
    except (TypeError, ValueError):
        sheet_id = 0
    for bill in bills or []:
        current = links.get(id(bill))
        if current and current[0] >= rank:
            continue
        links[id(bill)] = (rank, status, row, sheet_id)


def _link_bills_to_track(links, bills, status, track_row):
    """Link bills to a Tracksheet card (JC number + Baserow row id)."""
    if track_row is None:
        _link_bills(links, bills, status, "", 0)
        return
    if isinstance(track_row, str):
        _link_bills(links, bills, status, track_row, 0)
        return
    _link_bills(
        links,
        bills,
        status,
        getattr(track_row, "job_card", "") or "",
        _sheet_row_id_of(track_row),
    )


def _voucher_customer_and_ledgers(record):
    """Customer name + cleaned ledger lines for the Excel Vouchers sheet."""
    raw = getattr(record, "ledgers", "") or ""
    customer, ledgers = voucher_customer_and_ledgers(raw, getattr(record, "customer", "") or "")
    if not ledgers and raw.strip() and not customer:
        # Fallback when the list could not be split into names.
        return (getattr(record, "customer", "") or "").strip(), raw.strip()
    return customer, ledgers


def _one_bill_money(record):
    """Labour, spares, VAS, and with-GST total for this bill alone."""
    labour = record.labour
    spares = record.spares
    vas = record.vas
    total = format_money(parse_amount(record.amount)) if parse_amount(record.amount) else ""
    extra = ""
    if not _has_ledger_lines(record):
        return labour, spares, vas, total, extra
    parts = ledger_fill_parts(
        record.ledgers,
        record.ledamts,
        service_bill=is_service_bill(record.voucher_type),
        party_name=record.customer,
    )
    if parts["unreadable"]:
        return labour, spares, vas, total, "The ledger list could not be read."
    if is_claim_bill_parts(record.voucher_type):
        parts = apply_claim_parts_bucket(parts, record.ledgers)
    labour = format_money(parts["labour"]) if parts["labour"] else ""
    spares = format_money(parts["spares"]) if parts["spares"] else ""
    vas = ", ".join(parts["vas"])
    if parts["total"]:
        total = format_money(parts["total"])
    if parts["unknown"]:
        listed = ", ".join(
            f"{item['name']} {format_money(item['amount'])}" for item in parts["unknown"]
        )
        extra = f"Not in the ledger list: {listed}."
    return labour, spares, vas, total, extra


def _voucher_rows(tally_records, notes=None, links=None, read_at=""):
    notes = notes or {}
    links = links or {}
    rows = []
    for record in tally_records:
        has_jc = bool(record.job_card)
        note = notes.get(id(record), "")
        if not note and not has_jc:
            note = "No job card on this bill"
        labour, spares, vas, total, extra = _one_bill_money(record)
        if extra:
            note = (note + " " if note else "") + extra
        linked = links.get(id(record), (1, NO_JOB_CARD, "", 0))
        if len(linked) == 3:
            _rank, status, job_card_row = linked
            matched_sheet_row_id = 0
        else:
            _rank, status, job_card_row, matched_sheet_row_id = linked
        customer, ledgers = _voucher_customer_and_ledgers(record)
        ledger_lines = voucher_ledger_lines(
            record.ledgers,
            record.ledamts,
            party_name=record.customer,
        )
        rows.append(
            VoucherRow(
                voucher_number=record.bill,
                when=format_date(record.on),
                branch=record.branch,
                registration=record.vehicle,
                job_card=record.job_card,
                labour=labour,
                spares=spares,
                vas=vas,
                items=record.items,
                has_job_card=has_jc,
                note=note.strip(),
                voucher_type=record.voucher_type,
                job_card_row=job_card_row,
                total=total,
                customer=customer,
                ledgers=ledgers,
                status=status,
                read_at=read_at,
                matched_sheet_row_id=int(matched_sheet_row_id or 0),
                ledger_lines=ledger_lines,
            )
        )
    return rows


def _one_spelling_per_vehicle(track_records, tally_records, suggestion_records=None):
    """KL63G80 and KL63G0080 are one vehicle. The Tracksheet spelling is kept."""
    suggestion_records = list(suggestion_records or [])
    spelling = {}
    for record in list(track_records) + list(tally_records) + suggestion_records:
        if record.vehicle:
            spelling.setdefault(vehicle_key(record.vehicle), record.vehicle)

    def respell(records):
        out = []
        for record in records:
            wanted = spelling.get(vehicle_key(record.vehicle)) if record.vehicle else ""
            if wanted and wanted != record.vehicle:
                record = replace(record, vehicle=wanted)
            out.append(record)
        return out

    return respell(track_records), respell(tally_records), respell(suggestion_records)


def _year_from_sheet(track_records, tally_records):
    """A Tally bill takes the Tracksheet year of its job card.

    Job card and branch decide the job, so a card opened before 1 April and
    billed after it still pairs. When the sheet has that job card in more
    than one year, the bill keeps its own year.
    """
    years = defaultdict(set)
    for record in track_records:
        if record.job_card and record.financial_year:
            years[record.job_card].add(record.financial_year)
    out = []
    for record in tally_records:
        found = years.get(record.job_card) or set()
        if len(found) == 1 and record.financial_year not in found:
            record = replace(record, financial_year=next(iter(found)))
        out.append(record)
    return out


def _date_clusters(rows):
    """Split cards so each group spans at most 45 days. Undated cards stay together."""
    dated = sorted((row for row in rows if row.on), key=lambda row: row.on)
    clusters = []
    for row in dated:
        if clusters and _days_apart(clusters[-1][0].on, row.on) <= NEAR_MATCH_DAYS:
            clusters[-1].append(row)
        else:
            clusters.append([row])
    undated = [row for row in rows if not row.on]
    if undated:
        clusters.append(undated)
    return clusters


def _duplicate_outcome(track_rows, tally_rows):
    described = _describe(track_rows)
    described.mark = CHECK
    described.reason = (
        "This job card and vehicle are on the Tracksheet more than once. "
        "Nothing was changed."
    )
    described.track_bill = _bills(track_rows)
    described.tally_bills = _bills(tally_rows)
    _stamp_sheet(described, track_rows)
    _stamp_tally(described, tally_rows)
    return _set_category(described, ONE_MATCH)


def _days_apart(left, right):
    if not left or not right:
        return None
    return abs((left - right).days)


def _day_phrase(days):
    if days == 0:
        return "same day"
    if days == 1:
        return "1 day apart"
    return f"{days} days apart"


def _nearest_card(job_card, vehicle, bill_on, cards, customer, narration=""):
    """The closest Tracksheet card a bill with no exact match might belong to.

    Order: party customer, then narration customer, then same vehicle only
    (last resort when names still disagree). One character off and same last 4
    digits still need a customer name. The same job card is left out.
    """
    wanted = vehicle_key(vehicle)
    if not wanted:
        return None
    names = []
    for name in (customer, customer_in_narration(narration)):
        text = (name or "").strip()
        if text and text not in names:
            names.append(text)
    for name in names:
        found = _pick_nearest_card(
            job_card, wanted, bill_on, cards, customer=name, exact_vehicle_only=False
        )
        if found is not None:
            return found
    # Last resort: exact same plate within the date window, even if names differ.
    found = _pick_nearest_card(
        job_card, wanted, bill_on, cards, customer="", exact_vehicle_only=True
    )
    if found is None:
        return None
    card, sentence = found
    return card, sentence + " The customer names differ."


def _pick_nearest_card(job_card, wanted, bill_on, cards, customer="", exact_vehicle_only=False):
    """Pick one nearby card. Empty customer skips the name check (same vehicle only)."""
    serial = wanted[-4:] if len(wanted) >= 4 and wanted[-4:].isdigit() else ""
    need_customer = bool(customer)
    best = None
    for card in cards:
        if not card.job_card or not card.vehicle or card.job_card == job_card:
            continue
        if need_customer and not same_customer(customer, card.customer):
            continue
        found = vehicle_key(card.vehicle)
        if not found:
            continue
        days = _days_apart(bill_on, card.on)
        plain = matches_only_identical(wanted) or matches_only_identical(found)
        if found == wanted:
            if days is None or days > NEAR_MATCH_DAYS:
                continue
            kind, rank = "same", 0
        elif exact_vehicle_only or plain:
            continue
        elif len(found) == len(wanted) and sum(a != b for a, b in zip(found, wanted)) == 1:
            kind, rank = "character", 1
        elif serial and found[-4:] == serial and days is not None and days <= NEAR_MATCH_DAYS:
            kind, rank = "last4", 2
        else:
            continue
        item = (rank, days if days is not None else 10**6, card.job_card, card, kind, days)
        if best is None or item[:3] < best[:3]:
            best = item
    if best is None:
        return None
    _rank, _gap, _card_no, card, kind, days = best
    if kind == "character":
        detail = "one character off"
        if days is not None:
            detail = f"{detail}, {_day_phrase(days)}"
    elif kind == "same":
        detail = f"same vehicle, {_day_phrase(days)}"
    else:
        detail = f"same last 4 digits, {_day_phrase(days)}"
    sentence = f"Possible match: JC {card.job_card}, {card.vehicle}, {detail}."
    return card, sentence


def _same_registration_card(job_card, plate, bill_on, cards):
    """A Tracksheet card whose registration text matches the bill, digit for digit.

    The number is not a normal plate, so this is only a suggestion.
    """
    if not job_card or not plate:
        return None
    best = None
    for card in cards:
        if card.job_card != job_card or card.plate_text != plate:
            continue
        days = _days_apart(bill_on, card.on)
        if days is None or days > NEAR_MATCH_DAYS:
            continue
        item = (days, card.row_number, card)
        if best is None or item[:2] < best[:2]:
            best = item
    if best is None:
        return None
    days, _row, card = best
    sentence = (
        f"Possible match: JC {card.job_card}, {card.plate_text}, "
        f"same registration, {_day_phrase(days)}."
    )
    return card, sentence


def _same_branch(left, right) -> bool:
    return (left or "").strip().lower() == (right or "").strip().lower()


def _in_card_window(card_on, bill_on) -> bool:
    """True when the card is from 45 days before the bill through 7 days after it."""
    if not card_on or not bill_on:
        return False
    start = bill_on - timedelta(days=NEAR_MATCH_DAYS)
    end = bill_on + timedelta(days=CARD_AFTER_DAYS)
    return start <= card_on <= end


def _bill_on(rows):
    return next((row.on for row in rows if row.on), None)


def _plate_distance(left, right):
    """How many characters differ. None when the plates are not a 1-2 character typo."""
    a = vehicle_key(left)
    b = vehicle_key(right)
    if not a or not b or a == b:
        return None
    if matches_only_identical(a) or matches_only_identical(b):
        return None
    if len(a) != len(b):
        return None
    return sum(x != y for x, y in zip(a, b))


def _exact_in_window(track_groups, key, rows) -> bool:
    bill_on = _bill_on(rows)
    return any(_in_card_window(row.on, bill_on) for row in track_groups.get(key, []))


def _apply_match_rules(track_groups, tally_groups, loose_bills):
    """Move bills onto the Tracksheet card the matching rules choose.

    A bill that already has its job card on an in-window card stays there.
    Same vehicle and same date with a different job card joins that card.
    A one or two character vehicle difference stays on its own key and is
    marked for Write all. Two possible cards, or the same job card twice,
    are left for Check manually.
    """
    notes = {}
    bulk_keys = set()
    conflict_ids = set()
    conflict_reasons = {}
    cards = [(key, row) for key, rows in track_groups.items() for row in rows]
    taken = set()
    for key, rows in tally_groups.items():
        if _exact_in_window(track_groups, key, rows):
            taken.add(key)

    for src_key, rows in list(tally_groups.items()):
        if _exact_in_window(track_groups, src_key, rows):
            continue
        bill_on = _bill_on(rows)
        if not bill_on or not src_key[2]:
            continue
        year, jc, vehicle = src_key
        branch = rows[0].branch
        rule4 = []
        rule3 = []
        for ckey, card in cards:
            if not _in_card_window(card.on, bill_on) or card.on != bill_on:
                continue
            if ckey[1] == jc and _same_branch(card.branch, branch):
                distance = _plate_distance(card.vehicle, vehicle)
                if distance in (1, 2) and ckey not in rule4:
                    rule4.append(ckey)
            if (
                ckey not in taken
                and ckey[1] != jc
                and vehicle_key(card.vehicle) == vehicle_key(vehicle)
                and ckey not in rule3
            ):
                rule3.append(ckey)
        if (rule4 and rule3) or len(rule4) > 1 or len(rule3) > 1:
            conflict_ids.update(id(row) for row in rows)
            conflict_reasons[src_key] = (
                "This bill matches more than one Tracksheet card. Nothing was written."
            )
            continue
        if len(rule4) == 1:
            bulk_keys.add(src_key)
            continue
        if len(rule3) == 1:
            dest = rule3[0]
            moving = {id(row) for row in rows}
            tally_groups[src_key] = [row for row in tally_groups[src_key] if id(row) not in moving]
            if not tally_groups[src_key]:
                del tally_groups[src_key]
            tally_groups[dest].extend(rows)
            notes[dest] = f"The Tally bill carried JC {jc}."
            taken.add(dest)

    _pair_same_vehicle(track_groups, tally_groups, loose_bills, taken, bulk_keys, conflict_ids, notes)
    placed = {id(row) for rows in tally_groups.values() for row in rows}
    unplaced = [row for row in loose_bills if id(row) not in placed]
    return notes, bulk_keys, conflict_ids, conflict_reasons, unplaced


def _pair_same_vehicle(track_groups, tally_groups, loose_bills, taken, bulk_keys, conflict_ids, notes):
    """Pair unmatched bills and cards for one vehicle in date order.

    Used only when that vehicle has two or more bills or two or more cards
    still unmatched. A bill whose job card is already on a card is not here.
    """
    free_bills = []
    for key, rows in list(tally_groups.items()):
        if key in bulk_keys or key in taken or not key[2]:
            continue
        if any(id(row) in conflict_ids for row in rows):
            continue
        if _exact_in_window(track_groups, key, rows):
            continue
        if any(card_key[1] == key[1] for card_key in track_groups):
            continue
        free_bills.append((key, rows, _bill_on(rows), key[2]))
    for row in loose_bills:
        if row.vehicle and row.on:
            free_bills.append((None, [row], row.on, row.vehicle))

    free_cards = []
    for key, rows in track_groups.items():
        if key in taken or len(rows) != 1 or not key[2] or not rows[0].on:
            continue
        free_cards.append((key, rows[0].on, key[2]))

    by_vehicle_bills = defaultdict(list)
    by_vehicle_cards = defaultdict(list)
    for item in free_bills:
        by_vehicle_bills[vehicle_key(item[3])].append(item)
    for item in free_cards:
        by_vehicle_cards[vehicle_key(item[2])].append(item)

    for vehicle, bills in by_vehicle_bills.items():
        cards = by_vehicle_cards.get(vehicle, [])
        if len(bills) < 2 and len(cards) < 2:
            continue
        usable_cards = [
            card for card in cards
            if any(bill[2] and _in_card_window(card[1], bill[2]) for bill in bills)
        ]
        usable_bills = [
            bill for bill in bills
            if bill[2] and any(_in_card_window(card[1], bill[2]) for card in usable_cards)
        ]
        if len(usable_bills) != len(usable_cards) or not usable_bills:
            continue
        if len({card[1] for card in usable_cards}) != len(usable_cards):
            continue
        ordered_bills = sorted(usable_bills, key=lambda item: (item[2], item[0] or ("", "", "")))
        ordered_cards = sorted(usable_cards, key=lambda item: (item[1], item[0]))
        if not all(_in_card_window(card[1], bill[2]) for bill, card in zip(ordered_bills, ordered_cards)):
            continue
        for bill, card in zip(ordered_bills, ordered_cards):
            src_key, rows, _when, _vehicle = bill
            dest = card[0]
            if src_key is not None and src_key in tally_groups:
                moving = {id(row) for row in rows}
                tally_groups[src_key] = [row for row in tally_groups[src_key] if id(row) not in moving]
                if not tally_groups[src_key]:
                    del tally_groups[src_key]
            tally_groups[dest].extend(rows)
            printed = rows[0].job_card
            if printed and printed != dest[1]:
                notes[dest] = f"The Tally bill carried JC {printed}."
            taken.add(dest)


def _assign_vehicle_by_customer(track_records, tally_records):
    """Use the Tally vehicle when the Tracksheet registration is not a vehicle number.

    The job card and the branch have to be the same, and that job card's bills
    have to show one vehicle. The customer name is not required.
    """
    bills_for = defaultdict(list)
    for record in tally_records:
        if record.job_card and record.vehicle:
            bills_for[(record.financial_year, record.job_card)].append(record)
    filled = []
    taken = set()
    for record in track_records:
        if record.vehicle or not record.job_card:
            filled.append(record)
            continue
        bills = bills_for.get((record.financial_year, record.job_card), [])
        vehicles = {row.vehicle for row in bills}
        agreed = [row for row in bills if _same_branch(record.branch, row.branch)]
        agreed_vehicles = {row.vehicle for row in agreed}
        if len(vehicles) == 1 and len(agreed_vehicles) == 1:
            vehicle = next(iter(agreed_vehicles))
            filled.append(replace(record, vehicle=vehicle))
            taken.add((record.financial_year, record.job_card, vehicle))
        else:
            filled.append(record)
    return filled, taken


def _normalize_claim_bill(record):
    """Keep the job card and vehicle written on the claim bill itself."""
    found_card, found_vehicle = claim_identity(record.narration, record.reference)
    plate = "" if found_vehicle else (loose_plate(record.narration) or loose_plate(record.reference))
    if (
        record.job_card == found_card
        and record.vehicle == found_vehicle
        and record.plate_text == plate
    ):
        return record
    return replace(
        record,
        job_card=found_card,
        vehicle=found_vehicle,
        plate_text=plate,
    )


def _cards_for_claim_jc(job_card_number, branch, track_records):
    """One entry per year and vehicle. Duplicate rows of the same card count once."""
    found = {}
    for row in track_records:
        if row.job_card != job_card_number or not _same_branch(row.branch, branch):
            continue
        vehicle = vehicle_key(row.vehicle) if row.vehicle else ""
        found.setdefault((row.financial_year, vehicle), row)
    return list(found.values())


def _cards_for_claim_vehicle(vehicle, branch, track_records):
    """One entry per job card. Cards outside this compare are not in the list."""
    wanted = vehicle_key(vehicle)
    found = {}
    for row in track_records:
        if not row.job_card or not row.vehicle or not _same_branch(row.branch, branch):
            continue
        if vehicle_key(row.vehicle) != wanted:
            continue
        found.setdefault((row.financial_year, row.job_card), row)
    return list(found.values())


def _place_claim_bills(claim_bills, track_records, links, notes):
    """Voucher status only. A claim bill is not added to a job card."""
    for bill in claim_bills:
        jc_narration = job_card(bill.narration)
        jc_reference = job_card(bill.reference)
        vehicle_narration = vehicle_in_narration(bill.narration)
        vehicle_reference = vehicle_in_narration(bill.reference)
        found_card = jc_narration or jc_reference
        if found_card:
            place = "narration" if jc_narration else "reference"
            cards = _cards_for_claim_jc(found_card, bill.branch, track_records)
            if len(cards) == 1:
                _link_bills_to_track(links, [bill], MATCHED, cards[0])
                notes[id(bill)] = f"Claim bill. JC {found_card} was in the {place}."
            elif len(cards) > 1:
                _link_bills(links, [bill], CHECK, "")
                notes[id(bill)] = (
                    f"Claim bill. JC {found_card} is on more than one job card. Nothing was chosen."
                )
            else:
                _link_bills(links, [bill], NO_JOB_CARD, "")
                notes[id(bill)] = (
                    f"Claim bill. JC {found_card} is in the {place}. No job card on the Tracksheet."
                )
            continue
        found_vehicle = vehicle_narration or vehicle_reference
        if found_vehicle:
            place = "narration" if vehicle_narration else "reference"
            cards = _cards_for_claim_vehicle(found_vehicle, bill.branch, track_records)
            if len(cards) == 1:
                _link_bills_to_track(links, [bill], MATCHED, cards[0])
                notes[id(bill)] = f"Claim bill. The vehicle was in the {place}."
            elif len(cards) > 1:
                _link_bills(links, [bill], CHECK, "")
                notes[id(bill)] = (
                    "Claim bill. This vehicle is on more than one job card. Nothing was chosen."
                )
            else:
                _link_bills(links, [bill], NO_JOB_CARD, "")
                notes[id(bill)] = (
                    f"Claim bill. The vehicle was in the {place}. No job card on the Tracksheet."
                )
            continue
        _link_bills(links, [bill], NO_JOB_CARD, "")
        notes[id(bill)] = (
            "Claim bill. No vehicle or job card number in the narration or the reference."
        )


def compare(track_records, tally_records, service_types=None, suggestion_records=None):
    incoming = []
    claim_bills = []
    for record in tally_records or []:
        if is_left_out_sale(record.voucher_type):
            continue
        if is_claim_bill(record.voucher_type):
            claim_bills.append(_normalize_claim_bill(record))
            continue
        incoming.append(record)
    track_records, tally_records, suggestion_records = _one_spelling_per_vehicle(
        track_records, incoming, suggestion_records
    )
    track_records, claim_bills, _ = _one_spelling_per_vehicle(track_records, claim_bills, [])
    tally_records = _year_from_sheet(track_records, tally_records)
    chosen = None
    if service_types is not None:
        chosen = {str(name).strip() for name in service_types if str(name).strip()}

    def _service(record):
        if chosen is None:
            return is_service_bill(record.voucher_type)
        return str(record.voucher_type or "").strip() in chosen

    service_bills = [record for record in tally_records if _service(record)]
    tally_records = [record for record in tally_records if not _service(record)]
    zero_bills = [record for record in tally_records + service_bills if _is_zero_bill(record)]
    zero_ids = {id(record) for record in zero_bills}
    tally_records = [record for record in tally_records if id(record) not in zero_ids]
    service_bills = [record for record in service_bills if id(record) not in zero_ids]
    track_records, customer_vehicle_keys = _assign_vehicle_by_customer(
        track_records, tally_records
    )
    track_groups = defaultdict(list)
    tally_groups = defaultdict(list)
    tally_by_jc = defaultdict(list)
    outcomes = []
    # Keys where Tally had JC but no vehicle; vehicle taken from the only
    # Tracksheet row for that FY + job-card in this compare set.
    inferred_vehicle_keys = set()

    for record in track_records:
        if not record.job_card or not record.vehicle:
            outcome = Outcome(
                mark=CHECK,
                reason=_incomplete_card_reason(record),
                job_card=record.job_card,
                vehicle=record.vehicle,
                customer=record.customer,
                when=format_date(record.on),
                branch=record.branch,
                track_bill=record.bill,
                adviser=record.adviser,
                status=record.status,
                service=record.service,
            )
            _copy_job_fields(outcome, [record])
            _stamp_sheet(outcome, [record])
            outcomes.append(_set_category(outcome, ONE_MATCH))
            continue
        track_groups[_key(record)].append(record)

    vehicles_for_card = defaultdict(set)
    for year, card, vehicle in track_groups:
        vehicles_for_card[(year, card)].add(vehicle)

    links = {}
    loose_bills = []
    for record in tally_records:
        if record.job_card:
            tally_by_jc[record.job_card].append(record)

        if not record.job_card:
            if record.vehicle and record.on:
                loose_bills.append(record)
                continue
            outcome = Outcome(
                mark=CHECK,
                reason="This Tally bill has no job card number or no vehicle number. Nothing was changed.",
                job_card=record.job_card,
                vehicle=record.vehicle,
                customer=record.customer,
                when=format_date(record.on),
                branch=record.branch,
                tally_bills=_bills([record]),
                service=record.voucher_type,
                amount=record.amount,
            )
            _copy_job_fields(outcome, [record])
            _stamp_tally(outcome, [record])
            _link_bills(links, [record], NO_JOB_CARD, "")
            outcomes.append(_set_category(outcome, ONE_MATCH))
            continue

        if not record.vehicle:
            vehicles = vehicles_for_card.get(
                (record.financial_year, record.job_card), set()
            )
            only_vehicle = next(iter(vehicles)) if len(vehicles) == 1 else ""
            if only_vehicle and not matches_only_identical(only_vehicle):
                record = replace(record, vehicle=only_vehicle)
                inferred_vehicle_keys.add(_key(record))
            else:
                if len(vehicles) > 1:
                    reason = (
                        "This Tally bill has a job card but no vehicle number, and that "
                        "job card is on more than one vehicle on the Tracksheet. Please check it."
                    )
                elif only_vehicle:
                    reason = (
                        "This Tally bill has no vehicle number. "
                        f"The Tracksheet has {only_vehicle}. They were not matched, "
                        "because the bill does not show that same number. Nothing was changed."
                    )
                else:
                    reason = (
                        "This Tally bill has a job card but no vehicle number, and that "
                        "job card was not found on the Tracksheet. Nothing was changed."
                    )
                outcome = Outcome(
                    mark=CHECK,
                    reason=reason,
                    job_card=record.job_card,
                    vehicle=record.vehicle,
                    customer=record.customer,
                    when=format_date(record.on),
                    branch=record.branch,
                    tally_bills=_bills([record]),
                    service=record.voucher_type,
                    amount=record.amount,
                )
                _copy_job_fields(outcome, [record])
                _stamp_tally(outcome, [record])
                same_registration = _same_registration_card(
                    record.job_card,
                    record.plate_text,
                    record.on,
                    list(track_records) + list(suggestion_records or []),
                )
                if same_registration is not None:
                    card, sentence = same_registration
                    _copy_job_fields(outcome, [card])
                    _stamp_sheet(outcome, [card])
                    outcome.suggest_job_card = card.job_card
                    outcome.suggest_vehicle = card.plate_text
                    outcome.reason = (
                        "This bill is in Tally, but it is not on the Tracksheet. "
                        "Check it before adding a job card. "
                        + sentence
                    )
                    _link_bills(links, [record], NO_JOB_CARD, "")
                elif len(vehicles) > 1 or only_vehicle:
                    _link_bills(links, [record], CHECK, record.job_card)
                else:
                    _link_bills(links, [record], NO_JOB_CARD, "")
                outcomes.append(_set_category(outcome, ONE_MATCH))
                continue

        tally_groups[_key(record)].append(record)

    pair_notes, bulk_keys, conflict_ids, conflict_reasons, unplaced = _apply_match_rules(
        track_groups, tally_groups, loose_bills
    )
    for record in unplaced:
        outcome = Outcome(
            mark=CHECK,
            reason="This Tally bill has no job card number or no vehicle number. Nothing was changed.",
            job_card=record.job_card,
            vehicle=record.vehicle,
            customer=record.customer,
            when=format_date(record.on),
            branch=record.branch,
            tally_bills=_bills([record]),
            service=record.voucher_type,
            amount=record.amount,
        )
        _copy_job_fields(outcome, [record])
        _stamp_tally(outcome, [record])
        _link_bills(links, [record], NO_JOB_CARD, "")
        outcomes.append(_set_category(outcome, ONE_MATCH))

    card_groups = defaultdict(list)
    for key, rows in track_groups.items():
        card_groups[key].extend(rows)
    for record in suggestion_records or []:
        if record.job_card and record.vehicle:
            card_groups[_key(record)].append(record)

    attached, ambiguous_keys, unassigned, service_notes = link_service_bills(
        tally_groups, service_bills, card_groups
    )

    uncovered = 0
    handled = set()

    for (year, card), vehicles in sorted(vehicles_for_card.items()):
        if len(vehicles) < 2:
            continue
        members = _card_rows(track_groups, year, card, vehicles)
        tally_members = _card_rows(tally_groups, year, card, vehicles)
        described = _describe(members + tally_members)
        described.mark = CHECK
        described.reason = (
            "This job card number is used for different vehicles. "
            "They were kept apart. Nothing was changed."
        )
        described.track_bill = _bills(members)
        described.tally_bills = _bills(tally_members)
        _stamp_sheet(described, members)
        _stamp_tally(described, tally_members)
        _link_bills(links, tally_members, CHECK, card, _sheet_row_id_of(members[0]) if members else 0)
        outcomes.append(_set_category(described, ONE_MATCH))
        for vehicle in vehicles:
            handled.add((year, card, vehicle))
            service_key = (year, card, vehicle)
            services = [] if service_key in ambiguous_keys else attached.get(service_key, [])
            _link_bills(links, services, CHECK, card, _sheet_row_id_of(members[0]) if members else 0)

    near_cards = [
        record
        for record in list(track_records) + list(suggestion_records)
        if record.job_card and record.vehicle
    ]

    for key in sorted(set(track_groups) | set(tally_groups)):
        if key in handled:
            continue
        track_rows = track_groups.get(key, [])
        tally_rows = tally_groups.get(key, [])
        bill_on = _bill_on(tally_rows)
        if tally_rows and bill_on:
            track_rows = [row for row in track_rows if _in_card_window(row.on, bill_on)]

        if len(track_rows) > 1 and tally_rows:
            outcomes.append(_duplicate_outcome(track_rows, tally_rows))
            _link_bills_to_track(links, tally_rows, CHECK, track_rows[0])
            services = [] if key in ambiguous_keys else attached.get(key, [])
            _link_bills_to_track(links, services, CHECK, track_rows[0])
            continue
        if len(track_rows) > 1:
            for cluster in _date_clusters(track_rows):
                if len(cluster) > 1:
                    outcomes.append(_duplicate_outcome(cluster, []))
                else:
                    uncovered += 1
            continue

        if track_rows and tally_rows:
            track_bills = _bill_set(track_rows)
            tally_bills = _bill_set(tally_rows)
            described = _describe(track_rows + tally_rows)
            described.job_card = track_rows[0].job_card
            _stamp_sheet(described, track_rows)
            _stamp_tally(described, tally_rows)
            described.track_bill = _bills(track_rows)
            described.tally_bills = _bills(tally_rows)
            # No Bill # on Tracksheet: show Tally last-4 in the list (with Items from Tally).
            if not described.track_bill:
                described.track_bill = _last4_bills(tally_rows)
            tally_labour, tally_spares, _ = _tally_money(tally_rows)
            # VAS from every Tally bill for this JC (incl. other bills / T bills for same JC)
            jc = track_rows[0].job_card
            tally_vas = _vas_from_all_jc_bills(tally_by_jc, jc) or _join(r.vas for r in tally_rows if r.vas)
            described.tally_labour = tally_labour
            described.tally_spares = tally_spares
            described.tally_vas = tally_vas
            described.items = _tally_items(tally_rows)
            date_note = ""
            track_on = track_rows[0].on
            tally_on = next((row.on for row in tally_rows if row.on), None)
            if track_on and tally_on and track_on != tally_on:
                date_note = (
                    f" The job card date {format_date(track_on)} differs from the Tally bill date "
                    f"{format_date(tally_on)}."
                )
            if key in pair_notes:
                date_note += " " + pair_notes[key]
            if key in inferred_vehicle_keys:
                date_note += (
                    " Tally had no vehicle number, so this was matched to the only "
                    "Tracksheet row for this job card."
                )
            if key in customer_vehicle_keys:
                date_note += (
                    " The Tracksheet registration was not a vehicle number, so this "
                    "was matched by the job card and the branch."
                )

            ambiguous = key in ambiguous_keys
            services = [] if ambiguous else attached.get(key, [])
            fill = combine_fill(tally_rows, services)
            # Ledger fill is the with-tax total of Hirise plus the service bill.
            if fill and not ambiguous:
                tally_total = fill["total"]
                fill_labour = format_money(fill["labour"]) if fill["labour"] else ""
                fill_spares = format_money(fill["spares"]) if fill["spares"] else ""
            else:
                tally_total = tally_bill_total(tally_rows)
                fill_labour = tally_labour
                fill_spares = tally_spares

            def _emit(outcome, category):
                shown = fill if not ambiguous else combine_fill(tally_rows, [])
                _apply_fill_display(outcome, shown, tally_rows, ambiguous)
                _hold_for_amount_gap(outcome, shown)
                if not outcome.category:
                    _set_category(outcome, category)
                outcomes.append(outcome)

            if not tally_bills and track_bills:
                # Provisional — client may change Removed meaning later.
                described.mark = REMOVED
                described.reason = (
                    "Job card and vehicle match, but bill "
                    f"{described.track_bill or '—'} on the Tracksheet was not found in Tally "
                    "for these dates. Nothing was removed."
                    + date_note
                )
                _emit(described, NOT_MATCHING)
            else:
                sheet = track_rows[0]
                if not (fill and not ambiguous):
                    if fill_labour:
                        described.labour = fill_labour
                    if fill_spares:
                        described.spares = fill_spares
                    if tally_total:
                        described.amount = format_money(tally_total)
                billed = _billed_vas_words(fill, tally_vas)
                decision = _vas_for_bill_dates(
                    decide_vas(sheet.vas, billed),
                    list(tally_rows) + list(services),
                )
                if fill and not ambiguous:
                    fill = dict(fill)
                    fill["billed_vas"] = list(billed)
                    fill["vas"] = list(decision["proposed"])
                bills_same = track_bills == tally_bills
                labour_same = money_matches(sheet.labour, fill_labour)
                spares_same = money_matches(sheet.spares, fill_spares)
                total_same = money_matches(track_bill_total(sheet), tally_total)
                vas_same = vas_text_matches(sheet.vas, decision)
                described.vas = ", ".join(decision["proposed"])
                described.tally_vas = ", ".join(billed)
                blocked = _blocked_vas_reason(fill, decision)
                review = _review_vas_reason(decision)
                if blocked:
                    described.mark = CHECK
                    described.reason = (
                        "Job card and vehicle match. "
                        + blocked
                        + " Nothing was written."
                        + date_note
                    )
                    _emit(described, NOT_MATCHING)
                elif review:
                    described.mark = CHECK
                    differ = _money_differences(
                        bills_same, labour_same, spares_same, total_same
                    )
                    extra = ""
                    if differ:
                        extra = " " + ", ".join(differ) + (
                            " differs." if len(differ) == 1 else " differ."
                        )
                    described.reason = (
                        "Job card and vehicle match. "
                        + review
                        + extra
                        + date_note
                    )
                    _emit(described, NOT_MATCHING)
                elif (
                    bills_same
                    and labour_same
                    and spares_same
                    and total_same
                    and vas_same
                ):
                    described.mark = KEEP
                    described.reason = (
                        "Job card, vehicle, bill number, labour, spares, total, "
                        "and VAS match."
                        + date_note
                    )
                    _emit(described, BOTH_MATCH)
                else:
                    described.mark = ADDED
                    if not bills_same:
                        tally_bill = _last4_bills(tally_rows)
                        if tally_bill:
                            described.track_bill = tally_bill
                    differ = _money_differences(
                        bills_same,
                        labour_same,
                        spares_same,
                        total_same,
                        vas_same=vas_same,
                    )
                    bits = []
                    if described.track_bill:
                        bits.append(f"Bill # {described.track_bill}")
                    if fill_labour:
                        bits.append(f"Labour ₹{fill_labour}")
                    if fill_spares:
                        bits.append(f"Spares ₹{fill_spares}")
                    if tally_total:
                        bits.append(f"Total ₹{format_money(tally_total)}")
                    ready = (" Ready to fill: " + ", ".join(bits) + ".") if bits else ""
                    described.reason = (
                        "Job card and vehicle match. "
                        + ", ".join(differ)
                        + (" differs." if len(differ) == 1 else " differ.")
                        + ready
                        + date_note
                    )
                    _emit(described, NOT_MATCHING)
            voucher_status = MATCHED if described.mark in (ADDED, KEEP) else CHECK
            _link_bills_to_track(links, tally_rows, voucher_status, track_rows[0])
            _link_bills_to_track(links, services, voucher_status, track_rows[0])
            continue

        if tally_rows and not track_rows:
            year, card, tally_vehicle = key
            if any(id(row) in conflict_ids for row in tally_rows):
                described = _describe(tally_rows)
                described.mark = CHECK
                described.reason = conflict_reasons.get(
                    key,
                    "This bill matches more than one Tracksheet card. Nothing was written.",
                )
                _stamp_tally(described, tally_rows)
                described.tally_bills = _bills(tally_rows)
                if not described.category:
                    _set_category(described, ONE_MATCH)
                _link_bills(links, tally_rows, CHECK, "")
                outcomes.append(described)
                continue
            other_vehicles = []
            for (group_year, group_card, vehicle) in track_groups:
                if group_year != year or group_card != card or not vehicle or vehicle == tally_vehicle:
                    continue
                members = [
                    row for row in track_groups[(group_year, group_card, vehicle)]
                    if _in_card_window(row.on, bill_on)
                ]
                if members:
                    other_vehicles.append(vehicle)
            other_vehicles = sorted(set(other_vehicles))
            if other_vehicles:
                track_members = []
                for vehicle in other_vehicles:
                    track_members.extend(
                        row for row in track_groups[(year, card, vehicle)]
                        if _in_card_window(row.on, bill_on)
                    )
                described = _describe(track_members + tally_rows)
                described.mark = CHECK
                sheet_list = " and ".join(other_vehicles)
                distance = _plate_distance(sheet_list, tally_vehicle) if len(other_vehicles) == 1 else None
                same_day = bool(track_members) and all(row.on == bill_on for row in track_members)
                if key in bulk_keys and distance in (1, 2) and same_day and len(track_members) == 1:
                    described.allow_bulk_write = True
                    described.reason = (
                        f"Job Card {card} is on the Tracksheet for {sheet_list}. "
                        f"The Tally bill is for {tally_vehicle}. "
                        "The vehicle numbers do not match. "
                        "Bill #, Labour, Spares, Total, and VAS are ready to write. "
                        "The Tracksheet vehicle stays."
                    )
                else:
                    described.reason = (
                        f"Job Card {card} is on the Tracksheet for {sheet_list}. "
                        f"The Tally bill is for {tally_vehicle}. "
                        "The vehicle numbers do not match, so nothing was written. "
                        "Check which number is correct."
                    )
                described.customer = track_members[0].customer or described.customer
                described.vehicle = f"{sheet_list} / {tally_vehicle}"
                _stamp_sheet(described, track_members)
                _stamp_tally(described, tally_rows)
                described.track_bill = _bills(track_members)
                described.tally_bills = _bills(tally_rows)
                services = [] if key in ambiguous_keys else attached.get(key, [])
                fill = combine_fill(tally_rows, services)
                _apply_fill_display(
                    described,
                    fill if key not in ambiguous_keys else combine_fill(tally_rows, []),
                    tally_rows,
                    key in ambiguous_keys,
                )
                described.track_bill = _bills(track_members)
                described.mark = CHECK
                _hold_for_amount_gap(
                    described,
                    fill if key not in ambiguous_keys else combine_fill(tally_rows, []),
                )
                if not described.category:
                    _set_category(described, ONE_MATCH)
                _link_bills_to_track(links, tally_rows, CHECK, track_members[0])
                _link_bills_to_track(links, services, CHECK, track_members[0])
                outcomes.append(described)
                continue
            described = _describe(tally_rows)
            described.mark = CHECK
            described.reason = (
                "This bill is in Tally, but it is not on the Tracksheet. "
                "Check it before adding a job card."
            )
            _stamp_tally(described, tally_rows)
            described.tally_bills = _bills(tally_rows)
            services = [] if key in ambiguous_keys else attached.get(key, [])
            fill = combine_fill(tally_rows, services)
            _apply_fill_display(
                described,
                fill if key not in ambiguous_keys else combine_fill(tally_rows, []),
                tally_rows,
                key in ambiguous_keys,
            )
            if not described.category:
                _set_category(described, NOT_MATCHING)
            bill_on = min((row.on for row in tally_rows if row.on), default=None)
            near = _nearest_card(
                card,
                tally_vehicle,
                bill_on,
                near_cards,
                _join(row.customer for row in tally_rows),
                _join(row.narration for row in tally_rows if row.narration),
            )
            if near is not None:
                suggestion, sentence = near
                _stamp_sheet(described, [suggestion])
                described.suggest_job_card = suggestion.job_card
                described.suggest_vehicle = suggestion.vehicle
                described.reason = f"{described.reason} {sentence}"
            _link_bills(links, tally_rows, NO_JOB_CARD, "")
            _link_bills(links, services, NO_JOB_CARD, "")
            outcomes.append(described)
            continue

        if track_rows and not tally_rows:
            # The job card is in the dates, but no Hirise bill for it was read.
            # The bill may be on a later day, outside this compare. Leave it out.
            # A Tally bill for this job card under another vehicle is already
            # explained on that bill's Check row.
            year, card, _vehicle = key
            explained = any(
                group_year == year and group_card == card
                for (group_year, group_card, _group_vehicle) in tally_groups
            )
            if not explained:
                uncovered += 1

    for bill in unassigned:
        outcomes.append(_unassigned_service_outcome(bill))
        _link_bills(links, [bill], NO_JOB_CARD, "")

    for bill in service_bills:
        if id(bill) not in links:
            _link_bills(links, [bill], CHECK, "")

    for bill in zero_bills:
        outcomes.append(_zero_bill_outcome(bill))
        _link_bills(links, [bill], CHECK, "")

    _place_claim_bills(claim_bills, track_records, links, service_notes)

    track_from, track_to = _span(track_records)
    tally_from, tally_to = _span(tally_records)
    return CompareResult(
        outcomes=outcomes,
        vouchers=_voucher_rows(
            list(tally_records) + list(service_bills) + list(zero_bills) + list(claim_bills),
            service_notes,
            links,
            _read_stamp(),
        ),
        track_rows=len(track_records),
        tally_rows=len(tally_records) + sum(1 for bill in zero_bills if not _service(bill)),
        uncovered_rows=uncovered,
        track_from=track_from,
        track_to=track_to,
        tally_from=tally_from,
        tally_to=tally_to,
    )


def _card_rows(groups, year, card, vehicles):
    rows = []
    for vehicle in sorted(vehicles):
        rows.extend(groups.get((year, card, vehicle), []))
    return rows
