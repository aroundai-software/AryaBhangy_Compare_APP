import re
from datetime import date, datetime

_ORDER_JC = re.compile(r"JC(?:-[A-Z0-9]+)*-(\d{6})\b", re.IGNORECASE)
# HiRise order number, e.g. JC-KL10BB01-02-2627-002034. 2627 is the job card's year.
_ORDER_TOKEN = re.compile(r"\bJC(?:\s*-\s*[A-Z0-9]+)+", re.IGNORECASE)
_ORDER_YEAR = re.compile(r"JC-[A-Z0-9]+-\d{2}-(\d{2})(\d{2})-\d{6}", re.IGNORECASE)
_PLATE_PARTS = re.compile(r"([A-Z]{2}\d{2}[A-Z]{0,3})(\d{1,4})")
_CUSTOMER_NOISE = {
    "AND",
    "PRIVATE",
    "LIMITED",
    "LTD",
    "PVT",
    "DIRECTOR",
    "MOTORS",
    "THE",
    "MR",
    "MRS",
    "MS",
}
_LEADING_REFERENCE = re.compile(r"^\s*(\d{1,6})\s*/\s*(\d{2})\b")
# Allow spaces, hyphens, colons, and semicolons (Tally writes "KL; 42Z 3312" and "KA 19 H J 0759").
_VEHICLE = re.compile(
    r"\b([A-Z]{2})\s*[-:;]?\s*(\d{1,2})\s*[-:;]?\s*([A-Z](?:\s*[-:;]?\s*[A-Z]){0,2})\s*[-:;]?\s*(\d{1,4})\b",
    re.IGNORECASE,
)
# KL 42 579 and KL42579. The district is two digits and there is no letter series.
_VEHICLE_NO_LETTER = re.compile(
    r"\b([A-Z]{2})\s*[-:;]?\s*(\d{2})\s*[-:;]?\s*(\d{1,4})\b",
    re.IGNORECASE,
)
# Bharat series: 22BH1231B, also written 22 BH 1231 B. Year, BH, four digits, one or two letters.
_BH_VEHICLE = re.compile(
    r"\b(\d{2})\s*[-:;]?\s*BH\s*[-:;]?\s*(\d{4})\s*[-:;]?\s*([A-Z]{1,2})\b",
    re.IGNORECASE,
)
_COMPACT_VEHICLE = re.compile(r"^[A-Z]{2}\d{1,2}[A-Z]{1,3}\d{1,4}$")
_COMPACT_VEHICLE_FIND = re.compile(r"[A-Z]{2}\d{1,2}[A-Z]{1,3}\d{1,4}")
_EMPTY_BILL = {"", "0", "0.0", "00", "000", "-"}
# Only this Tally voucher type is compared. Receipts, journals, AMC, warranty, and spares are left out.
HIRISE_INVOICE_SERVICE = "hirise invoice service"


def as_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, int):
        return str(value)
    return str(value).strip()


def as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = as_text(value)
    if not text:
        return None
    for fmt in (
        "%Y-%m-%d",
        "%d %b %Y",
        "%d-%b-%Y",
        "%d-%b-%y",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d/%m/%y",
        "%d-%m-%y",
    ):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        return None


def financial_year(value) -> str:
    current = as_date(value)
    if current is None:
        return ""
    start = current.year if current.month >= 4 else current.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def financial_year_from_reference(value) -> str:
    match = _LEADING_REFERENCE.search(as_text(value))
    if not match:
        return ""
    start = 2000 + int(match.group(2))
    return f"{start}-{str(start + 1)[-2:]}"


def financial_year_from_order(value) -> str:
    """Job card year from a HiRise order number (JC-KL100001-02-2627-007063 is 2026-27)."""
    match = _ORDER_YEAR.search(re.sub(r"\s+", "", as_text(value)))
    if not match:
        return ""
    first, second = int(match.group(1)), int(match.group(2))
    if second != (first + 1) % 100:
        return ""
    return f"{2000 + first}-{match.group(2)}"


def job_card(value) -> str:
    """Job-card number from a tracksheet cell, a Tally reference, or a HiRise order number.

    An invoice number such as HO/SS1690/26-27 is not a job card.
    """
    text = as_text(value)
    if not text:
        return ""
    compact = re.sub(r"\s+", "", text)
    found = _ORDER_JC.search(compact)
    if found:
        return found.group(1)
    match = _LEADING_REFERENCE.search(text)
    if match:
        return match.group(1).zfill(6)
    if re.search(r"[A-Za-z]", text):
        return ""
    if re.fullmatch(r"\d{1,6}", text):
        return text.zfill(6)
    return ""


def _bharat_vehicle(text) -> str:
    match = _BH_VEHICLE.search(text)
    if not match:
        return ""
    year, serial, letters = match.groups()
    return f"{year}BH{serial}{letters.upper()}"


def vehicle_in_text(value) -> str:
    text = _ORDER_TOKEN.sub(" ", as_text(value)).upper()
    if not text:
        return ""
    bharat = _bharat_vehicle(text)
    if bharat:
        return bharat
    match = _VEHICLE.search(text)
    if match:
        state, district, letters, serial = match.groups()
        letters = re.sub(r"[^A-Z]", "", letters.upper())
        return f"{state.upper()}{district.zfill(2)}{letters}{serial}"
    plain = _VEHICLE_NO_LETTER.search(text)
    if not plain:
        return ""
    state, district, serial = plain.groups()
    return f"{state.upper()}{district}{serial}"


def vehicle_in_narration(value) -> str:
    """Vehicle in a Tally narration or reference.

    The HiRise order number is skipped. Angamaly's dealer code KL10BB01 in
    JC-KL10BB01-02-2627-002034 has the shape of a vehicle number.
    """
    return vehicle_in_text(_ORDER_TOKEN.sub(" ", as_text(value)))


_NARRATION_CUSTOMER = re.compile(
    r"Customer\s*Name\s*:\s*(.+?)(?:,\s*(?:Jobcard|Vehicle|Reg|Model)\b|$)",
    re.IGNORECASE,
)


def customer_in_narration(value) -> str:
    """Customer name written in a Tally narration, if present.

    Hirise often puts the shop name here while the party ledger keeps the
    legal name, e.g. Customer Name : YMCA ALUVA PROJECT.
    """
    text = as_text(value)
    if not text:
        return ""
    match = _NARRATION_CUSTOMER.search(text)
    if not match:
        return ""
    return re.sub(r"\s+", " ", match.group(1)).strip(" ,;-")


def same_customer(left, right) -> bool:
    """True when the two names share a word, once the vehicle number is removed.

    Tally often writes the vehicle on the end of the party name. The Tracksheet
    sometimes joins two spellings with "and".
    """
    return bool(_customer_words(left) & _customer_words(right))


def _customer_words(value):
    text = _BH_VEHICLE.sub(" ", as_text(value).upper())
    text = _VEHICLE.sub(" ", text)
    text = _COMPACT_VEHICLE_FIND.sub(" ", text)
    words = set()
    for word in re.findall(r"[A-Z]+", text):
        if len(word) < 2 or word in _CUSTOMER_NOISE:
            continue
        words.add(word)
    return words


def is_plain_vehicle(value) -> bool:
    """True for a number with no letter series, such as KL42579."""
    return bool(_VEHICLE_NO_LETTER.fullmatch(as_text(value).upper()))


def is_bharat_vehicle(value) -> bool:
    """True for a Bharat-series number, such as 22BH1231B."""
    return bool(_BH_VEHICLE.fullmatch(as_text(value).upper()))


def matches_only_identical(value) -> bool:
    """These numbers match only when Tally and the Tracksheet show the same one."""
    return is_plain_vehicle(value) or is_bharat_vehicle(value)


def vehicle_key(value) -> str:
    """Vehicle for matching only. The last part is padded to 4 digits (KL63G80 is KL63G0080).

    A number with no letter is not padded. KL42579 matches KL 42 579, and it
    does not match KL420579.
    """
    text = as_text(value).upper()
    if is_plain_vehicle(text) or is_bharat_vehicle(text):
        return text
    match = _PLATE_PARTS.fullmatch(text)
    if not match:
        return text
    return match.group(1) + match.group(2).zfill(4)


_LOOSE_PLATE = re.compile(r"([A-Z]{2})(\d{2})([0-9][A-Z]|[A-Z][0-9])(\d{3,4})(?!\d)")


def loose_plate(value) -> str:
    """Registration text that has a digit where the letter series should be.

    KL440P3067 and "KL 44 0P 3067" are the same text. A normal plate is left
    to vehicle_in_text, so this stays empty for KL44P3067.
    """
    if vehicle_in_text(value):
        return ""
    compact = re.sub(r"[^A-Z0-9]", "", as_text(value).upper())
    match = _LOOSE_PLATE.search(compact)
    if not match:
        return ""
    state, district, series, serial = match.groups()
    return f"{state}{district}{series}{serial}"


def vehicle_cell(value) -> str:
    parsed = vehicle_in_text(value)
    if parsed:
        return parsed
    compact = re.sub(r"[^A-Z0-9]", "", as_text(value).upper())
    if not compact:
        return ""
    if _COMPACT_VEHICLE.fullmatch(compact):
        return compact
    # Party name often prefixes the reg when separators are stripped
    # (e.g. RAINAKA19HJ0759). Prefer the last plate-shaped match.
    matches = list(_COMPACT_VEHICLE_FIND.finditer(compact))
    if matches:
        return matches[-1].group(0)
    return ""


def is_hirise_invoice_service(value) -> bool:
    return " ".join(as_text(value).lower().split()) == HIRISE_INVOICE_SERVICE


def _fold_bill_kind(value) -> str:
    folded = as_text(value).upper().replace("_", " ").replace("-", " ")
    return " ".join(folded.split())


def is_service_bill(value) -> bool:
    """Aluva service bill (AMC, anti-rust, and similar). Not a receipt or journal.

    Tally's voucher type is "SERVICE BILL -GST". Older notes used "SERVICE BILL_GST".
    Branch types such as "SERVICE BILL - GST MARAMPILLY" are left out.
    """
    return _fold_bill_kind(value) == "SERVICE BILL GST"


_CLAIM_BILLS = {"CLAIM BILL LABOUR", "CLAIM BILL PARTS"}
# Vehicle and accessory sales. They are not workshop jobs.
_LEFT_OUT_SALES = {
    "SALES TEFLON GST",
    "SALES ANTI RUST COATING GST",
    "SALES SAPRES GST",
}


def is_claim_bill(value) -> bool:
    """Insurer claim for labour or parts. Not a job-card bill and not a service bill."""
    return _fold_bill_kind(value) in _CLAIM_BILLS


def is_claim_bill_parts(value) -> bool:
    """Insurer claim for parts / spares only."""
    return _fold_bill_kind(value) == "CLAIM BILL PARTS"


def is_claim_bill_labour(value) -> bool:
    """Insurer claim for labour only."""
    return _fold_bill_kind(value) == "CLAIM BILL LABOUR"


def is_left_out_sale(value) -> bool:
    """Teflon, anti-rust coating, and sapres sales. These are not read."""
    return _fold_bill_kind(value) in _LEFT_OUT_SALES


def claim_identity(narration, reference=""):
    """Job card and vehicle written on a claim bill.

    The party name is not used. The HiRise order token is skipped, so a dealer
    code inside that token is not read as the vehicle.
    """
    narration = as_text(narration)
    reference = as_text(reference)
    return (
        job_card(narration) or job_card(reference),
        vehicle_in_narration(narration) or vehicle_in_narration(reference),
    )


def voucher_types_to_read(names):
    """Ticked types, without the three sales types that are left out."""
    chosen = []
    for name in names or []:
        text = as_text(name)
        if text and not is_left_out_sale(text) and text not in chosen:
            chosen.append(text)
    return chosen


def service_type_names(names):
    """Ticked types that join a job card as a service bill."""
    chosen = []
    for name in names or []:
        text = as_text(name)
        if not text or text in chosen:
            continue
        if is_hirise_invoice_service(text) or is_claim_bill(text) or is_left_out_sale(text):
            continue
        chosen.append(text)
    return chosen


def bill_number(value) -> str:
    text = as_text(value).upper().replace(" ", "")
    if text in _EMPTY_BILL:
        return ""
    return text


def bill_compare_key(value) -> str:
    """Key used to decide whether Tally and tracksheet bills are the same.

    Hirise voucher numbers are long (e.g. KL10000126006515). The tracksheet
    Bill Number is the last four digits of that voucher (6515).
    """
    text = bill_number(value)
    if not text:
        return ""
    digits = re.sub(r"\D", "", text)
    if digits and (re.search(r"[A-Z]", text) or len(digits) > 4):
        return digits[-4:]
    return text


def item_keys(value) -> set:
    """Normalised item names for comparing Tracksheet Items vs Tally stock lines."""
    text = as_text(value)
    if not text:
        return set()
    keys = set()
    for chunk in text.replace(";", ",").replace("\n", ",").split(","):
        name = " ".join(chunk.upper().split())
        if name:
            keys.add(name)
    return keys


def items_missing(track_items, tally_items) -> list:
    """Tally item names that are not already on the tracksheet Items field."""
    track = item_keys(track_items)
    tally = item_keys(tally_items)
    missing = sorted(tally - track)
    return missing


def format_date(value) -> str:
    current = as_date(value)
    if current is None:
        return ""
    return current.strftime("%d %b %Y")


def format_amount(value) -> str:
    text = as_text(value).replace(",", "")
    if not text:
        return ""
    try:
        number = float(text)
    except ValueError:
        return as_text(value)
    if number.is_integer():
        return f"{int(number):,}"
    return f"{number:,.2f}"
