"""Read-only requests to a Tally company that is already open.

These requests export data. They do not import, alter, or close the company.
"""

import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta

from compare.money import (
    classify_voucher,
    restore_ledger_text,
    set_comma_items,
    set_comma_ledgers,
)
from compare.normalize import (
    as_date,
    as_text,
    bill_number,
    financial_year,
    financial_year_from_order,
    claim_identity,
    is_claim_bill,
    is_hirise_invoice_service,
    is_left_out_sale,
    job_card,
    loose_plate,
    vehicle_cell,
    vehicle_in_narration,
    vehicle_in_text,
)
from compare.records import Record

GATEWAY = "http://127.0.0.1:9000"


def apply_tally_port(port):
    """Point later Tally reads at this port on this computer."""
    global GATEWAY
    try:
        number = int(str(port).strip())
    except (TypeError, ValueError) as error:
        raise ValueError("Tally port must be a number.") from error
    if number < 1 or number > 65535:
        raise ValueError("Tally port must be from 1 to 65535.")
    GATEWAY = f"http://127.0.0.1:{number}"
    return number
HIRISE = "Hirise Invoice Service"
# The open company uses the hyphenated name. The underscore spelling is kept
# so an export that still carries it is not dropped.
SERVICE_BILL_NAMES = ("SERVICE BILL -GST", "SERVICE BILL_GST")


def _post(xml, timeout=12):
    request = urllib.request.Request(
        GATEWAY,
        data=xml.encode("utf-8"),
        headers={"Content-Type": "text/xml"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def _function_xml(name):
    return f"""<ENVELOPE>
 <HEADER>
  <VERSION>1</VERSION>
  <TALLYREQUEST>Export</TALLYREQUEST>
  <TYPE>Function</TYPE>
  <ID>{name}</ID>
 </HEADER>
 <BODY><DESC><FUNCPARAMLIST></FUNCPARAMLIST></DESC></BODY>
</ENVELOPE>"""


def _result_text(text):
    """Value of RESULT, or empty when Tally answered without one."""
    if "<ERRORMSG>" in text:
        return ""
    root = ET.fromstring(text)
    result = root.find(".//RESULT")
    if result is None or not (result.text or "").strip():
        return ""
    return result.text.strip()


def _function(name, timeout=8):
    text = _post(_function_xml(name), timeout=timeout)
    value = _result_text(text)
    if not value:
        if "<ERRORMSG>" in text:
            raise RuntimeError(_error_text(text))
        raise RuntimeError("Tally did not return " + name)
    return value


def current_company(timeout=8):
    """Open company name. Empty string when Tally answers but no company is loaded."""
    status = tally_status(timeout=timeout)
    if not status["online"]:
        raise RuntimeError("Tally is offline.")
    return status["name"]


def active_company(timeout=3):
    """The company Tally is using now. Empty when offline or no company is loaded."""
    status = tally_status(timeout=timeout)
    return status["name"] if status["online"] else ""


def tally_status(timeout=3):
    """Online when the gateway answers; company name when one is loaded.

    Offline only when Tally does not answer (closed, wrong port, timeout).
    Online with an empty name means Tally is up but no company is selected.
    """
    try:
        text = _post(_function_xml("$$CurrentCompany"), timeout=timeout)
    except Exception:
        return {"online": False, "name": "", "period": None}
    try:
        name = _result_text(text)
    except ET.ParseError:
        name = ""
    period = None
    try:
        period = current_period(timeout=timeout)
    except Exception:
        period = None
    return {"online": True, "name": name or "", "period": period}


def current_period(timeout=8):
    """The period Tally is showing on the gateway. This is not the year in the company name."""
    xml = """<ENVELOPE>
 <HEADER>
  <VERSION>1</VERSION>
  <TALLYREQUEST>Export</TALLYREQUEST>
  <TYPE>Data</TYPE>
  <ID>Open Period</ID>
 </HEADER>
 <BODY>
  <DESC>
   <STATICVARIABLES>
    <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
   </STATICVARIABLES>
   <TDL>
    <TDLMESSAGE>
     <REPORT NAME="Open Period">
      <FORMS>Open Period</FORMS>
     </REPORT>
     <FORM NAME="Open Period">
      <TOPPARTS>Open Period</TOPPARTS>
      <XMLTAG>PERIOD</XMLTAG>
     </FORM>
     <PART NAME="Open Period">
      <TOPLINES>Open Period</TOPLINES>
      <SCROLLED>Vertical</SCROLLED>
     </PART>
     <LINE NAME="Open Period">
      <FIELDS>Period From, Period To</FIELDS>
     </LINE>
     <FIELD NAME="Period From">
      <SET>$$String:##SVFromDate</SET>
      <XMLTAG>FROM</XMLTAG>
     </FIELD>
     <FIELD NAME="Period To">
      <SET>$$String:##SVToDate</SET>
      <XMLTAG>TO</XMLTAG>
     </FIELD>
    </TDLMESSAGE>
   </TDL>
  </DESC>
 </BODY>
</ENVELOPE>"""
    return period_from_xml(_post(xml, timeout=timeout))


def period_from_xml(text):
    root = ET.fromstring(text)
    start = as_date(_tag_text(root, "FROM"))
    end = as_date(_tag_text(root, "TO"))
    if start is None or end is None:
        raise RuntimeError("Tally did not return the current period.")
    return start, end


def period_covers(period_start, period_end, start, end):
    values = (period_start, period_end, start, end)
    if not all(isinstance(value, date) for value in values):
        return False
    return period_start <= start <= end <= period_end


def _tag_text(root, tag):
    for node in root.iter(tag):
        if node.text and node.text.strip():
            return node.text.strip()
    return ""


def current_date(timeout=8):
    from compare.normalize import as_date as parse_date

    return parse_date(_function("$$SystemDate", timeout=timeout)) or parse_date(_function("$$MachineDate", timeout=timeout))


def _error_text(text):
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return "Tally could not answer. Leave the company open and try again."
    messages = [node.text.strip() for node in root.iter("ERRORMSG") if node.text]
    return " ".join(messages) or "Tally could not answer. Leave the company open and try again."


_VOUCHER_TYPE_XML = """<ENVELOPE>
 <HEADER>
  <VERSION>1</VERSION>
  <TALLYREQUEST>Export</TALLYREQUEST>
  <TYPE>Collection</TYPE>
  <ID>Voucher Types</ID>
 </HEADER>
 <BODY>
  <DESC>
   <STATICVARIABLES>
    <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
   </STATICVARIABLES>
   <TDL>
    <TDLMESSAGE>
     <COLLECTION NAME="Voucher Types" ISMODIFY="No">
      <TYPE>VoucherType</TYPE>
      <FETCH>Name</FETCH>
     </COLLECTION>
    </TDLMESSAGE>
   </TDL>
  </DESC>
 </BODY>
</ENVELOPE>"""

_voucher_type_cache_company = None
_voucher_type_cache = None


def _local_tag(node):
    return node.tag.rsplit("}", 1)[-1].upper()


def voucher_types_from_xml(text):
    """One entry per voucher type: the name on the bill, then every spelling.

    Tally's list and $VoucherTypeName use the name on the type. A language
    name or alias can differ by a space or a capital. That spelling belongs
    to the same type and is not a second voucher type.
    """
    root = ET.fromstring(text)
    masters = []
    seen = set()
    for node in root.iter():
        if _local_tag(node) != "VOUCHERTYPE":
            continue
        bill = (node.attrib.get("NAME") or "").strip()
        spellings = []
        for name_node in node.iter():
            if name_node is node or _local_tag(name_node) != "NAME":
                continue
            value = (name_node.text or "").strip()
            if value and value not in spellings:
                spellings.append(value)
        if not bill and spellings:
            bill = spellings[0]
        if not bill or bill in seen:
            continue
        if bill not in spellings:
            spellings.insert(0, bill)
        seen.add(bill)
        masters.append((bill, spellings))
    return masters


def voucher_type_alias_map(masters):
    """Spellings that are not themselves a voucher type, pointed at the bill name.

    A real type name wins. An alias that repeats another type's name is left
    out, so the compare does not move that type's bills.
    """
    bills = {bill for bill, _spellings in masters}
    aliases = {}
    for bill, spellings in masters:
        for spelling in spellings:
            if spelling != bill and spelling not in bills and spelling not in aliases:
                aliases[spelling] = bill
    return aliases


def _voucher_type_catalog(timeout=12, refresh=False):
    """Bill name and spellings for the open company. Read-only."""
    global _voucher_type_cache_company, _voucher_type_cache
    company = ""
    try:
        company = current_company(timeout=min(int(timeout or 8), 8))
    except Exception:
        company = ""
    if (
        not refresh
        and company
        and company == _voucher_type_cache_company
        and _voucher_type_cache is not None
    ):
        return _voucher_type_cache
    text = _post(_VOUCHER_TYPE_XML, timeout=timeout)
    if "<ERRORMSG>" in text and "<VOUCHERTYPE" not in text.upper():
        raise RuntimeError(_error_text(text))
    masters = voucher_types_from_xml(text)
    if company:
        _voucher_type_cache_company = company
        _voucher_type_cache = masters
    return masters


def voucher_type_names(timeout=12):
    """The name printed on each bill. One row per voucher type."""
    names, _aliases = voucher_type_listing(timeout=timeout)
    return names


def voucher_type_listing(timeout=12):
    """Bill names, and alias spellings that should tick the same type."""
    masters = _voucher_type_catalog(timeout=timeout, refresh=True)
    names = [bill for bill, _spellings in masters]
    return names, voucher_type_alias_map(masters)


def _fold_voucher_type(name):
    """Letters of a voucher type with the spaces removed.

    SERVICE BILL ( NEW) and SERVICE BILL (NEW) are the same type. A hyphen
    or another word is a different type, so those characters stay.
    """
    return "".join(as_text(name).split()).casefold()


def resolve_voucher_type_names(chosen, timeout=12):
    """Every spelling to request for the ticked types.

    A saved tick is always requested. When it is a current type, an alias,
    or the same letters with different spaces and only one type matches,
    the list name and that type's aliases are requested too. An alias that
    is itself another type's name is left out, so that type's bills stay out.
    A name Tally does not know is kept, so a saved type is still requested.
    """
    selected = []
    for name in chosen or []:
        text = as_text(name).strip()
        if text and text not in selected:
            selected.append(text)
    if not selected:
        return []
    try:
        masters = _voucher_type_catalog(timeout=timeout)
    except Exception:
        return selected
    bills = {bill: spellings for bill, spellings in masters}
    alias_to_bill = voucher_type_alias_map(masters)
    fold_hits = {}
    for bill, spellings in masters:
        for spelling in spellings:
            fold_hits.setdefault(_fold_voucher_type(spelling), set()).add(bill)
    requested = []

    def add(name):
        if name and name not in requested:
            requested.append(name)

    for name in selected:
        add(name)
        if name in bills:
            target = name
        elif name in alias_to_bill:
            target = alias_to_bill[name]
        else:
            hits = fold_hits.get(_fold_voucher_type(name), ())
            target = next(iter(hits)) if len(hits) == 1 else None
        if not target:
            continue
        add(target)
        for spelling in bills.get(target, ()):
            if spelling == target or spelling not in bills:
                add(spelling)
    return requested


def hirise_on_day(day, timeout=8, voucher_types=None):
    """Read one day of the chosen voucher types."""
    return hirise_between(day, day, timeout=timeout, voucher_types=voucher_types)


def _voucher_type_formula(name):
    safe = as_text(name).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    safe = safe.replace('"', "")
    return f'$$IsEqual:$VoucherTypeName:"{safe}"'


def hirise_between(start, end, timeout=45, voucher_types=None):
    """Read the chosen voucher types for a date range in one Tally export.

    Belongsto keeps the walk inside SVFromDate–SVToDate, instead of every
    voucher of this type in the company. With no list, Hirise Invoice Service
    and SERVICE BILL -GST are read.
    """
    names = [as_text(name) for name in (voucher_types or (HIRISE, *SERVICE_BILL_NAMES)) if as_text(name)]
    if not names:
        names = [HIRISE, *SERVICE_BILL_NAMES]
    names = [name for name in names if not is_left_out_sale(name)]
    if not names:
        return []
    # A comma inside a ledger or stock name splits the export. Load the open
    # company's real comma names first. Ledger pieces join when the counts do
    # not match. Stock pieces join only when they spell one stock item.
    ensure_comma_ledgers(timeout=timeout)
    ensure_comma_items(timeout=timeout)
    stamp_from = start.strftime("%Y%m%d")
    stamp_to = end.strftime("%Y%m%d")
    shown_from = start.strftime("%d-%b-%Y")
    shown_to = end.strftime("%d-%b-%Y")
    keep_type = " OR ".join(_voucher_type_formula(name) for name in names)
    # A cancelled bill stays in Tally after a new one is created. Leave it out.
    keep = f"({keep_type}) AND NOT $IsCancelled"
    xml = f"""<ENVELOPE>
 <HEADER>
  <VERSION>1</VERSION>
  <TALLYREQUEST>Export</TALLYREQUEST>
  <TYPE>Data</TYPE>
  <ID>Hirise Lines</ID>
 </HEADER>
 <BODY>
  <DESC>
   <STATICVARIABLES>
    <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
    <SVFROMDATE>{stamp_from}</SVFROMDATE>
    <SVTODATE>{stamp_to}</SVTODATE>
   </STATICVARIABLES>
   <TDL>
    <TDLMESSAGE>
     <REPORT NAME="Hirise Lines">
      <FORMS>Hirise Lines</FORMS>
      <SET>SVFromDate : $$Date:"{shown_from}"</SET>
      <SET>SVToDate : $$Date:"{shown_to}"</SET>
     </REPORT>
     <FORM NAME="Hirise Lines">
      <TOPPARTS>Hirise Lines</TOPPARTS>
      <XMLTAG>BILLS</XMLTAG>
     </FORM>
     <PART NAME="Hirise Lines">
      <TOPLINES>Hirise Lines</TOPLINES>
      <REPEAT>Hirise Lines : Hirise Lines Coll</REPEAT>
      <SCROLLED>Vertical</SCROLLED>
     </PART>
     <LINE NAME="Hirise Lines">
      <FIELDS>HLDate, HLNo, HLParty, HLNarr, HLRef, HLItems, HLLedges, HLLedAmts, HLType, HLCancelled</FIELDS>
      <XMLTAG>BILL</XMLTAG>
     </LINE>
     <FIELD NAME="HLDate"><SET>$Date</SET><XMLTAG>DATE</XMLTAG></FIELD>
     <FIELD NAME="HLNo"><SET>$VoucherNumber</SET><XMLTAG>VCHNO</XMLTAG></FIELD>
     <FIELD NAME="HLParty"><SET>$PartyLedgerName</SET><XMLTAG>PARTY</XMLTAG></FIELD>
     <FIELD NAME="HLNarr"><SET>$Narration</SET><XMLTAG>NARR</XMLTAG></FIELD>
     <!-- FullList (not EXPLODE — EXPLODE crashed Tally TDL). Plain $StockItemName:
          a formula inside FullList returned blank ITEMS. A comma inside a stock
          name is joined later only when that name is a stock item. -->
     <FIELD NAME="HLRef"><SET>$Reference</SET><XMLTAG>REF</XMLTAG></FIELD>
     <FIELD NAME="HLItems"><SET>$$FullList:AllInventoryEntries:$StockItemName</SET><XMLTAG>ITEMS</XMLTAG></FIELD>
     <FIELD NAME="HLLedges"><SET>$$FullList:AllLedgerEntries:$LedgerName</SET><XMLTAG>LEDGERS</XMLTAG></FIELD>
     <FIELD NAME="HLLedAmts"><SET>$$FullList:AllLedgerEntries:$Amount</SET><XMLTAG>LEDAMTS</XMLTAG></FIELD>
     <FIELD NAME="HLType"><SET>$VoucherTypeName</SET><XMLTAG>VCHTYPE</XMLTAG></FIELD>
     <FIELD NAME="HLCancelled"><SET>$IsCancelled</SET><XMLTAG>CANCELLED</XMLTAG></FIELD>
     <COLLECTION NAME="Hirise Lines Coll" ISMODIFY="No">
      <TYPE>Voucher</TYPE>
      <BELONGSTO>Yes</BELONGSTO>
      <FILTER>HLKeep</FILTER>
      <FETCH>PartyLedgerName, Narration, Reference, VoucherTypeName, IsCancelled, AllInventoryEntries, AllInventoryEntries.StockItemName, AllLedgerEntries, AllLedgerEntries.LedgerName, AllLedgerEntries.Amount</FETCH>
     </COLLECTION>
     <SYSTEM TYPE="Formulae" NAME="HLKeep">{keep}</SYSTEM>
    </TDLMESSAGE>
   </TDL>
  </DESC>
 </BODY>
</ENVELOPE>"""
    text = _post(xml, timeout=timeout)
    if "ERRORMSG" in text and "<BILL" not in text.upper() and "<VOUCHER" not in text.upper():
        raise RuntimeError(_error_text(text))
    return _vouchers_from_xml(text, names)


_STILL_READING = (
    "Tally is still reading the bills. Wait until Tally responds, "
    "then run Compare again."
)


def _tally_still_reading(error):
    """True when the app stopped waiting but Tally may still be building the list."""
    if isinstance(error, OSError):
        return True
    return isinstance(getattr(error, "reason", None), OSError)


_comma_cache_company = None

_LEDGER_LIST_XML = """<ENVELOPE>
 <HEADER>
  <VERSION>1</VERSION>
  <TALLYREQUEST>Export</TALLYREQUEST>
  <TYPE>Collection</TYPE>
  <ID>All Ledgers</ID>
 </HEADER>
 <BODY>
  <DESC>
   <STATICVARIABLES>
    <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
   </STATICVARIABLES>
   <TDL>
    <TDLMESSAGE>
     <COLLECTION NAME="All Ledgers">
      <TYPE>Ledger</TYPE>
     </COLLECTION>
    </TDLMESSAGE>
   </TDL>
  </DESC>
 </BODY>
</ENVELOPE>"""


def ensure_comma_ledgers(timeout=60):
    """Load comma-containing ledger names for the open company. Read-only.

    A failure leaves the list empty. Those bills stay unread, as before.
    """
    global _comma_cache_company
    try:
        company = current_company(timeout=min(int(timeout or 8), 8))
    except Exception:
        return
    if company and company == _comma_cache_company:
        return
    try:
        names = _comma_ledger_names(timeout=max(int(timeout or 60), 30))
    except Exception:
        names = []
    set_comma_ledgers(names)
    _comma_cache_company = company


_item_cache_company = None

_STOCK_ITEM_XML = """<ENVELOPE>
 <HEADER>
  <VERSION>1</VERSION>
  <TALLYREQUEST>Export</TALLYREQUEST>
  <TYPE>Collection</TYPE>
  <ID>Stock Items</ID>
 </HEADER>
 <BODY>
  <DESC>
   <STATICVARIABLES>
    <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
   </STATICVARIABLES>
   <TDL>
    <TDLMESSAGE>
     <COLLECTION NAME="Stock Items" ISMODIFY="No">
      <TYPE>StockItem</TYPE>
      <FETCH>Name</FETCH>
     </COLLECTION>
    </TDLMESSAGE>
   </TDL>
  </DESC>
 </BODY>
</ENVELOPE>"""


def ensure_comma_items(timeout=60):
    """Load stock-item names that contain a comma. Read-only.

    A failure leaves the list unloaded, and the older join stays in use.
    """
    global _item_cache_company
    try:
        company = current_company(timeout=min(int(timeout or 8), 8))
    except Exception:
        return
    if company and company == _item_cache_company:
        return
    try:
        names = _comma_stock_names(timeout=max(int(timeout or 60), 30))
    except Exception:
        return
    set_comma_items(names)
    _item_cache_company = company


def _comma_stock_names(timeout=60):
    raw = _post(_STOCK_ITEM_XML, timeout=timeout)
    raw = re.sub(r"&#(?:0|[1-8]|1[12]|1[4-9]|2\d|3[01]);", "", raw)
    raw = re.sub(r"&#x0*(?:[0-8]|[bB]|[cC]|1[0-9a-fA-F]);", "", raw)
    root = ET.fromstring(raw)
    names = []
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] != "STOCKITEM":
            continue
        name = (node.attrib.get("NAME") or "").strip()
        if "," in name:
            names.append(name)
    return names


def _comma_ledger_names(timeout=60):
    raw = _post(_LEDGER_LIST_XML, timeout=timeout)
    raw = re.sub(r"&#(?:0|[1-8]|1[12]|1[4-9]|2\d|3[01]);", "", raw)
    raw = re.sub(r"&#x0*(?:[0-8]|[bB]|[cC]|1[0-9a-fA-F]);", "", raw)
    root = ET.fromstring(raw)
    names = []
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] != "LEDGER":
            continue
        name = " ".join((node.attrib.get("NAME") or "").split())
        if re.search(r",\s+", name):
            names.append(name)
    return names


def hirise_vouchers(start, end, timeout=8, progress=None, voucher_types=None):
    """Read Hirise Invoice Service one day at a time.

    A whole-range export keeps Tally's screen busy until every bill in the
    dates is built. One day answers quickly, and the next day is not sent
    until this day has answered. If a day does not answer, stop.
    """
    if not isinstance(start, date) or not isinstance(end, date) or end < start:
        raise RuntimeError("Choose a From date and a To date.")
    if (end - start).days > 31:
        raise RuntimeError("Choose 31 days or fewer.")

    if progress is not None:
        progress(start, 0)
    day_timeout = max(int(timeout or 8), 30)
    try:
        return _hirise_by_day(
            start, end, timeout=day_timeout, progress=progress, voucher_types=voucher_types
        )
    except _TallyDatesNotHonoured:
        # Tally would not open one chosen day. Read whole months instead; every
        # Tally mode accepts the 1st of a month, and the app keeps only the
        # dates that were asked for.
        return _hirise_by_span(
            start, end, timeout=day_timeout, progress=progress, voucher_types=voucher_types
        )


class _TallyDatesNotHonoured(Exception):
    """Tally answered a date request with vouchers from other dates."""


_WRONG_DATES = (
    "Tally did not return the dates that were asked for. In Tally, open the "
    "company, check the period (Alt+F2) and that Tally is not in Educational "
    "Mode, then run Compare again."
)


def _hirise_by_day(start, end, timeout, progress=None, voucher_types=None):
    """Read each day only after Tally has answered for that day.

    A day that comes back with vouchers from another date is never accepted:
    Tally ignored the day, so the whole read changes to month spans.
    """
    records = []
    day = start
    number = 1
    while day <= end:
        if progress is not None:
            progress(day, len(records))
        try:
            found = hirise_on_day(day, timeout=timeout, voucher_types=voucher_types)
        except Exception as error:
            if _tally_still_reading(error):
                raise RuntimeError(_STILL_READING) from error
            raise
        if any(record.on is not None and record.on != day for record in found):
            raise _TallyDatesNotHonoured(day)
        for record in found:
            record.row_number = number
            records.append(record)
            number += 1
        day += timedelta(days=1)
    if progress is not None:
        progress(end, len(records))
    return records


def _first_of_next_month(day):
    if day.month == 12:
        return date(day.year + 1, 1, 1)
    return date(day.year, day.month + 1, 1)


def _hirise_by_span(start, end, timeout, progress=None, voucher_types=None):
    """Read from the 1st of the first month to the 1st after the last month.

    Those two dates are always accepted by Tally, even where it refuses other
    single days. Only vouchers dated start..end are kept.
    """
    span_from = date(start.year, start.month, 1)
    span_to = _first_of_next_month(end)
    if progress is not None:
        progress(start, 0)
    try:
        found = hirise_between(
            span_from,
            span_to,
            timeout=max(int(timeout or 8), 120),
            voucher_types=voucher_types,
        )
    except Exception as error:
        if _tally_still_reading(error):
            raise RuntimeError(_STILL_READING) from error
        raise
    if any(record.on is not None and not (span_from <= record.on <= span_to) for record in found):
        raise RuntimeError(_WRONG_DATES)
    # Tally keeps the period it was given. A period that lost its end date, or
    # that does not cover the span, means part of the span was never read.
    try:
        shown_from, shown_to = current_period(timeout=timeout)
    except RuntimeError as error:
        raise RuntimeError(_WRONG_DATES) from error
    except Exception as error:
        if _tally_still_reading(error):
            raise RuntimeError(_STILL_READING) from error
        raise
    if shown_from > span_from or shown_to < span_to:
        raise RuntimeError(_WRONG_DATES)
    records = []
    for record in found:
        if record.on is not None and not (start <= record.on <= end):
            continue
        record.row_number = len(records) + 1
        records.append(record)
    if progress is not None:
        progress(end, len(records))
    return records


def _vouchers_from_xml(text, allowed=None):
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise RuntimeError("Tally sent a reply that could not be read.") from error
    bills = [node for node in root.iter("BILL") if _child(node, "PARTY") or _child(node, "NARR") or _child(node, "VCHNO")]
    bills = [
        node
        for node in bills
        if _keep_voucher_type(_child(node, "VCHTYPE"), allowed) and not _is_cancelled(_child(node, "CANCELLED"))
    ]
    if bills:
        return [_record_from_bill(node, index) for index, node in enumerate(bills, start=1)]
    records = []
    for index, node in enumerate(root.iter("VOUCHER"), start=1):
        voucher_type = _child(node, "VOUCHERTYPENAME")
        if voucher_type and not _keep_voucher_type(voucher_type, allowed):
            continue
        if _is_cancelled(_child(node, "ISCANCELLED")):
            continue
        on = as_date(_child(node, "DATE"))
        reference = _child(node, "REFERENCE")
        party = _child(node, "PARTYLEDGERNAME")
        narration = _child(node, "NARRATION")
        vehicle = (
            vehicle_in_text(party)
            or vehicle_in_narration(narration)
            or vehicle_in_narration(reference)
        )
        if not vehicle:
            vehicle = vehicle_cell(party)
        voucher_type = voucher_type or HIRISE
        found_card, found_vehicle, found_plate = _bill_identity(
            voucher_type,
            narration,
            reference,
            job_card(narration) or job_card(reference),
            vehicle,
            "" if vehicle else (loose_plate(party) or loose_plate(narration) or loose_plate(reference)),
        )
        records.append(
            Record(
                source="tally",
                branch="",
                on=on,
                financial_year=financial_year_from_order(narration)
                or financial_year_from_order(reference)
                or financial_year(on),
                job_card=found_card,
                vehicle=found_vehicle,
                plate_text=found_plate,
                customer=as_text(party).split("-")[0].strip(),
                bill=bill_number(_child(node, "VOUCHERNUMBER")),
                amount=_amount(_child(node, "AMOUNT")),
                voucher_type=voucher_type,
                status="",
                service=voucher_type,
                adviser="",
                row_number=index,
                narration=narration,
                reference=reference,
            )
        )
    return records


def _record_from_bill(node, index):
    party = _child(node, "PARTY")
    narration = _child(node, "NARR")
    reference = _child(node, "REF")
    on = as_date(_child(node, "DATE"))
    vehicle = vehicle_in_text(party) or vehicle_in_narration(narration)
    if not vehicle:
        vehicle = vehicle_cell(party)
    items = _items_from_bill(node)
    ledgers = _list_text(_child(node, "LEDGERS"))
    # Do NOT run _list_text on LEDAMTS — it splits "1,413.48" into "1" and "413.48".
    ledamts = _amount_list_text(_child(node, "LEDAMTS"))
    classified = classify_voucher(items, ledgers, ledamts, party_name=party)
    ledgers = restore_ledger_text(ledgers, ledamts)
    voucher_type = _child(node, "VCHTYPE") or HIRISE
    found_card, found_vehicle, found_plate = _bill_identity(
        voucher_type,
        narration,
        reference,
        job_card(narration),
        vehicle,
        "" if vehicle else (loose_plate(party) or loose_plate(narration)),
    )
    return Record(
        source="tally",
        branch="",
        on=on,
        financial_year=financial_year_from_order(narration) or financial_year(on),
        job_card=found_card,
        vehicle=found_vehicle,
        plate_text=found_plate,
        customer=as_text(party).split("-")[0].strip(),
        bill=bill_number(_child(node, "VCHNO")),
        amount=classified.get("grand_total")
        or classified["labour"]
        or classified["spares"]
        or "0",
        voucher_type=voucher_type,
        status="",
        service=voucher_type,
        adviser="",
        row_number=index,
        items=classified["items"] or items,
        labour=classified["labour"],
        spares=classified["spares"],
        vas=classified["vas"],
        ledgers=ledgers,
        ledamts=ledamts,
        narration=narration,
        reference=reference,
    )


def _bill_identity(voucher_type, narration, reference, job_card_value, vehicle, plate_text):
    """Claim bills keep only the vehicle and job card written in the narration or reference."""
    if not is_claim_bill(voucher_type):
        return job_card_value, vehicle, plate_text
    found_card, found_vehicle = claim_identity(narration, reference)
    if found_vehicle:
        return found_card, found_vehicle, ""
    return found_card, "", loose_plate(narration) or loose_plate(reference)


def _items_from_bill(node):
    """Stock item names from ITEMS FullList (tagged or legacy); stored newline-joined."""
    from compare.money import join_name_list, split_item_list

    # Optional ITEM tags if present; otherwise FullList text.
    names = []
    for item in node.findall("ITEM"):
        name = as_text(_child(item, "NAME"))
        if not name:
            name = as_text(item.text)
        if name:
            names.append(name)
    if names:
        return join_name_list(names)
    return join_name_list(split_item_list(_child(node, "ITEMS")))


def _list_text(value):
    """Normalise a Tally FullList string of ledger/VAS-style names."""
    from compare.money import join_name_list, split_name_list

    return join_name_list(split_name_list(value))


def _amount_list_text(value):
    """Keep Tally amount FullList intact (thousand commas must stay with the number)."""
    from compare.money import split_amount_list

    text = as_text(value)
    if not text:
        return ""
    # Normalise newlines to commas, then re-tokenise amounts safely.
    compact = text.replace("\r", ",").replace("\n", ",")
    amounts = split_amount_list(compact)
    return ",".join(amounts) if amounts else compact


def _is_cancelled(value):
    """Tally exports a cancelled voucher as Yes. A blank flag is a live voucher."""
    return as_text(value).lower() in {"yes", "true", "1"}


def _keep_voucher_type(voucher_type, allowed=None):
    """Old exports omit the type and are Hirise. Receipts and journals are dropped."""
    names = [as_text(name) for name in (allowed or (HIRISE, *SERVICE_BILL_NAMES)) if as_text(name)]
    if not as_text(voucher_type):
        return any(is_hirise_invoice_service(name) for name in names)
    return as_text(voucher_type) in names


def _child(node, name):
    found = node.find(name)
    if found is None or found.text is None:
        return ""
    return found.text.strip()


def _amount(value):
    text = as_text(value).replace(",", "")
    if not text:
        return ""
    try:
        number = abs(float(text))
    except ValueError:
        return as_text(value)
    if number.is_integer():
        return f"{int(number):,}"
    return f"{number:,.2f}"
