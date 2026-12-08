from collections import defaultdict
from dataclasses import replace
from datetime import timedelta

from compare.money import (
    decide_vas,
    format_money,
    join_name_list,
    ledger_fill_parts,
    money_matches,
    parse_amount,
    split_item_list,
    split_name_list,
    tally_bill_total,
    track_bill_total,
    vas_text_matches,
)
from compare.normalize import (
    bill_compare_key,
    format_date,
    is_service_bill,
    matches_only_identical,
    same_customer,
    vehicle_key,
)
from compare.records import CompareResult, Outcome, VoucherRow

ADDED = "Added to track"
REMOVED = "Removed from tracksheet"
CHECK = "Check manually"
KEEP = "No change"
NEAR_MATCH_DAYS = 45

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
        key=lambda record: (0 if record.source == "tracksheet" else 1, record.on or "", record.row_number),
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
    ordered = sorted(records, key=lambda record: (record.on or "", record.row_number))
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


def _item_name_keys(value):
    """Item names compared without regard to order or capital letters."""
    return {
        " ".join(name.upper().split())
        for name in split_item_list(value)
        if " ".join(name.upper().split())
    }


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
    """True when the service bill falls from the job card date through the next day.

    The Tracksheet has no delivery date. The Hirise bill date is that day:
    the service bill joins through the day after it.
    """
    if not bill_on or not card_on or not delivery_on:
        return False
    last = delivery_on + timedelta(days=1)
    if card_on > last:
        return False
    return card_on <= bill_on <= last


def _service_matches(bill, hirise_rows, card_groups):
    """Hirise bills this service bill belongs with.

    A job card on the service bill wins. Otherwise the same vehicle, and the
    service bill's date falls on the Hirise bill's day or between the job card
    date and the day after the Hirise bill.
    """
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
            by_job[_key(row)].append(row)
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
    hirise_rows = [row for rows in tally_groups.values() for row in rows]
    attached = defaultdict(list)
    ambiguous = set()
    unassigned = []
    notes = {}
    for bill in service_bills:
        matches = _service_matches(bill, hirise_rows, card_groups)
        jobs = []
        seen = set()
        for row in matches:
            key = _key(row)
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
                    "the job card date and the day after the Hirise bill"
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
        bill_total = parts["total"] or parse_amount(row.amount)
        total += bill_total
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
            "vas": [],
            "unknown": [],
            "unreadable": True,
        }
    return {
        "labour": round(labour, 2),
        "spares": round(spares, 2),
        "total": round(total, 2),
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
    "covers that date, from the job card date through the day after the Hirise bill. "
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


def _review_vas_reason(decision) -> str:
    sentences = list(decision["conflicts"])
    for word in decision["removal"]:
        sentences.append(
            f"{word} is on the Tracksheet and no bill carries its ledger. "
            "It was kept for review."
        )
    return " ".join(sentences)


def _money_differences(
    bills_same, labour_same, spares_same, total_same, items_same, vas_same=True
) -> list:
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
    if not items_same:
        differ.append("Items")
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
            "and the day after the Hirise bill. "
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


def _voucher_rows(tally_records, notes=None):
    notes = notes or {}
    rows = []
    for record in tally_records:
        has_jc = bool(record.job_card)
        note = notes.get(id(record), "")
        if not note and not has_jc:
            note = "No job card on this bill"
        labour = record.labour
        spares = record.spares
        vas = record.vas
        if _has_ledger_lines(record):
            parts = ledger_fill_parts(
                record.ledgers,
                record.ledamts,
                service_bill=is_service_bill(record.voucher_type),
                party_name=record.customer,
            )
            labour = format_money(parts["labour"]) if parts["labour"] else ""
            spares = format_money(parts["spares"]) if parts["spares"] else ""
            vas = ", ".join(parts["vas"])
            if parts["unreadable"]:
                note = (note + " " if note else "") + "The ledger list could not be read."
            elif parts["unknown"]:
                listed = ", ".join(
                    f"{item['name']} {format_money(item['amount'])}" for item in parts["unknown"]
                )
                note = (note + " " if note else "") + f"Not in the ledger list: {listed}."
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
                note=note,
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


def _nearest_card(job_card, vehicle, bill_on, cards, customer):
    """The closest Tracksheet card a bill with no exact match might belong to.

    One character off, or the same last 4 digits within NEAR_MATCH_DAYS.
    The customer name has to agree. The same job card is left out: that case
    is already Check manually.
    """
    wanted = vehicle_key(vehicle)
    if not wanted:
        return None
    serial = wanted[-4:] if len(wanted) >= 4 and wanted[-4:].isdigit() else ""
    best = None
    for card in cards:
        if not card.job_card or not card.vehicle or card.job_card == job_card:
            continue
        if not same_customer(customer, card.customer):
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
        elif plain:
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


def _assign_vehicle_by_customer(track_records, tally_records):
    """Use the Tally vehicle when the Tracksheet registration is not a vehicle number.

    The job card and the customer name have to be the same, and that job card's
    bills have to show one vehicle. A different customer stays apart.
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
        agreed = [row for row in bills if same_customer(record.customer, row.customer)]
        agreed_vehicles = {row.vehicle for row in agreed}
        if len(vehicles) == 1 and len(agreed_vehicles) == 1:
            vehicle = next(iter(agreed_vehicles))
            filled.append(replace(record, vehicle=vehicle))
            taken.add((record.financial_year, record.job_card, vehicle))
        else:
            filled.append(record)
    return filled, taken


def compare(track_records, tally_records, service_types=None, suggestion_records=None):
    track_records, tally_records, suggestion_records = _one_spelling_per_vehicle(
        track_records, tally_records, suggestion_records
    )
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

    for record in tally_records:
        if record.job_card:
            tally_by_jc[record.job_card].append(record)

        if not record.job_card:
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
                outcomes.append(_set_category(outcome, ONE_MATCH))
                continue

        tally_groups[_key(record)].append(record)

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
        outcomes.append(_set_category(described, ONE_MATCH))
        for vehicle in vehicles:
            handled.add((year, card, vehicle))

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

        if len(track_rows) > 1 and tally_rows:
            outcomes.append(_duplicate_outcome(track_rows, tally_rows))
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
                    f" The job card date {format_date(track_on)} differs from bill date "
                    f"{format_date(tally_on)}."
                )
            if key in inferred_vehicle_keys:
                date_note += (
                    " Tally had no vehicle number, so this was matched to the only "
                    "Tracksheet row for this job card."
                )
            if key in customer_vehicle_keys:
                date_note += (
                    " The Tracksheet registration was not a vehicle number, so this "
                    "was matched by the job card and customer name."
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
                _apply_fill_display(outcome, fill if not ambiguous else combine_fill(tally_rows, []), tally_rows, ambiguous)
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
                decision = decide_vas(sheet.vas, billed)
                if fill and not ambiguous:
                    fill = dict(fill)
                    fill["billed_vas"] = list(billed)
                    fill["vas"] = list(decision["proposed"])
                bills_same = track_bills == tally_bills
                labour_same = money_matches(sheet.labour, fill_labour)
                spares_same = money_matches(sheet.spares, fill_spares)
                total_same = money_matches(track_bill_total(sheet), tally_total)
                vas_same = vas_text_matches(sheet.vas, decision)
                items_same = _item_name_keys(sheet.items) == _item_name_keys(described.items)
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
                        bills_same, labour_same, spares_same, total_same, items_same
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
                    and items_same
                ):
                    described.mark = KEEP
                    described.reason = (
                        "Job card, vehicle, bill number, labour, spares, total, "
                        "VAS, and items match."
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
                        items_same,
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
            continue

        if tally_rows and not track_rows:
            year, card, tally_vehicle = key
            other_vehicles = sorted(
                {
                    vehicle
                    for (group_year, group_card, vehicle) in track_groups
                    if group_year == year
                    and group_card == card
                    and vehicle
                    and vehicle != tally_vehicle
                }
            )
            if other_vehicles:
                track_members = []
                for vehicle in other_vehicles:
                    track_members.extend(track_groups[(year, card, vehicle)])
                described = _describe(track_members + tally_rows)
                described.mark = CHECK
                sheet_list = " and ".join(other_vehicles)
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
                if not described.category:
                    _set_category(described, ONE_MATCH)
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
            )
            if near is not None:
                suggestion, sentence = near
                _stamp_sheet(described, [suggestion])
                described.suggest_job_card = suggestion.job_card
                described.suggest_vehicle = suggestion.vehicle
                described.reason = f"{described.reason} {sentence}"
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

    for bill in zero_bills:
        outcomes.append(_zero_bill_outcome(bill))

    track_from, track_to = _span(track_records)
    tally_from, tally_to = _span(tally_records)
    return CompareResult(
        outcomes=outcomes,
        vouchers=_voucher_rows(
            list(tally_records) + list(service_bills) + list(zero_bills),
            service_notes,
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
