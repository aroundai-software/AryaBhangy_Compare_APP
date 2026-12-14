from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from compare.engine import ADDED, CHECK, KEEP, REMOVED
from compare.money import voucher_customer_and_ledgers

# Hand-update columns only.
JOB_HEADERS = [
    "Action Status",
    "JC Number",
    "Date",
    "Registration",
    "Customer Name",
    "Service Type",
    "Adviser",
    "Technician",
    "Tracksheet VAS",
    "Tally VAS",
    "Items",
    "Bill Number",
    "Labour (before GST)",
    "Spares (before GST)",
    "Total (with GST)",
    "Reason",
]

VOUCHER_HEADERS = [
    "Voucher Number",
    "Date",
    "Branch",
    "Voucher Type",
    "Registration",
    "JC Number",
    "Job Card Row",
    "Labour",
    "Spares",
    "VAS",
    "Total",
    "Customer name",
    "Ledger Lines",
    "Item Lines",
    "Status",
    "Note",
    "Read At",
]

# Soft caps so long Items/Reason text does not stretch the sheet endlessly.
JOB_WIDTH_CAPS = [20, 12, 14, 16, 28, 28, 14, 14, 24, 24, 48, 14, 12, 12, 14, 55]
VOUCHER_WIDTH_CAPS = [22, 12, 14, 26, 16, 12, 14, 12, 12, 22, 12, 28, 40, 48, 16, 40, 18]
# Columns that may wrap (0-based). Others stay one line so rows stay short.
JOB_WRAP_COLS = frozenset({10, 15})  # Items, Reason
VOUCHER_WRAP_COLS = frozenset({12, 13, 15})  # Ledger Lines, Item Lines, Note

HEADER_FILL = PatternFill("solid", fgColor="1F4D3A")
HEADER_FONT = Font(color="FFFFFF", bold=True, name="Calibri", size=11)
STATUS_FONTS = {
    ADDED: Font(color="FFFFFF", bold=True, name="Calibri", size=11),
    REMOVED: Font(color="FFFFFF", bold=True, name="Calibri", size=11),
    CHECK: Font(color="FFFFFF", bold=True, name="Calibri", size=11),
    KEEP: Font(color="FFFFFF", bold=True, name="Calibri", size=11),
}
HEADER_ALIGN = Alignment(vertical="center", horizontal="left", wrap_text=True)
BODY_ALIGN = Alignment(vertical="top", horizontal="left", wrap_text=False)
WRAP_ALIGN = Alignment(vertical="top", horizontal="left", wrap_text=True)

FILLS = {
    ADDED: PatternFill("solid", fgColor="166534"),
    REMOVED: PatternFill("solid", fgColor="9B2C2C"),
    CHECK: PatternFill("solid", fgColor="B45309"),
    KEEP: PatternFill("solid", fgColor="57534E"),
}

_HEADER_HEIGHT = 30
_BASE_ROW_HEIGHT = 18
_LINE_HEIGHT = 13
_MAX_ROW_HEIGHT = 90


def summary_lines(result, track_path, tally_path, tally_records, skipped=0):
    """Kept for CLI/log use. Not written into the Excel workbook."""
    return [
        "Aryabhangy Tracksheet compare",
        f"Tracksheet: {track_path}",
        f"Tally: {tally_path}",
        f"{ADDED}: {result.count(ADDED)}",
        f"{REMOVED}: {result.count(REMOVED)}",
        f"{CHECK}: {result.count(CHECK)}",
        f"{KEEP}: {result.count(KEEP)}",
    ]


def _job_cells(outcome):
    return [
        outcome.mark,
        outcome.job_card,
        outcome.when,
        outcome.vehicle,
        outcome.customer,
        outcome.service,
        outcome.adviser,
        outcome.technician,
        outcome.sheet_vas,
        outcome.tally_vas,
        outcome.items,
        outcome.track_bill,
        outcome.labour,
        outcome.spares,
        outcome.amount,
        outcome.reason,
    ]


def _voucher_cells(row):
    customer = (getattr(row, "customer", None) or "").strip()
    ledgers = (getattr(row, "ledgers", None) or "").strip()
    # Old saved compares stored the full Tally list in ledgers with no customer.
    derived_customer, derived_ledgers = voucher_customer_and_ledgers(ledgers)
    if not customer:
        customer = derived_customer
    # Always drop CGST / SGST / ROUNDOFF / SERVICE-GST noise for Excel.
    if derived_ledgers or derived_customer:
        ledgers = derived_ledgers
    return [
        row.voucher_number,
        row.when,
        row.branch,
        row.voucher_type,
        row.registration,
        row.job_card,
        row.job_card_row,
        row.labour,
        row.spares,
        row.vas,
        row.total,
        customer,
        ledgers,
        row.items,
        row.status,
        row.note,
        row.read_at,
    ]


def _text(value) -> str:
    if value is None:
        return ""
    return str(value).replace("\r\n", "\n").replace("\r", "\n")


def _line_count(value) -> int:
    text = _text(value)
    if not text:
        return 1
    return text.count("\n") + 1


def _display_width(value) -> int:
    text = _text(value)
    if not text:
        return 0
    return max(len(line) for line in text.split("\n"))


def fit_column_widths(headers, rows, caps) -> list[float]:
    """Column widths from headers and cell text, capped per column."""
    widths = []
    for index, header in enumerate(headers):
        cap = caps[index] if index < len(caps) else 40
        widths.append(float(min(max(len(header) + 2, 8), cap)))
    for row in rows:
        for index, value in enumerate(row):
            if index >= len(widths):
                break
            cap = caps[index] if index < len(caps) else 40
            needed = _display_width(value) + 2
            if needed > widths[index]:
                widths[index] = float(min(needed, cap))
    return widths


def row_height_for(values, wrap_cols) -> float:
    """Row height from wrapped columns only; keeps normal rows short."""
    lines = 1
    for index in wrap_cols:
        if index < len(values):
            lines = max(lines, _line_count(values[index]))
    lines = min(lines, 6)
    return float(min(_BASE_ROW_HEIGHT + _LINE_HEIGHT * (lines - 1), _MAX_ROW_HEIGHT))


def _style_header(sheet):
    for cell in sheet[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = HEADER_ALIGN
    sheet.row_dimensions[1].height = _HEADER_HEIGHT


def _apply_row(sheet, row_idx, values, wrap_cols, status_mark=None):
    for col, value in enumerate(values, start=1):
        cell = sheet.cell(row_idx, col, value)
        cell.alignment = WRAP_ALIGN if (col - 1) in wrap_cols else BODY_ALIGN
    status = sheet.cell(row_idx, 1)
    if status_mark and status_mark in FILLS:
        status.fill = FILLS[status_mark]
        status.font = STATUS_FONTS.get(status_mark) or HEADER_FONT
    sheet.row_dimensions[row_idx].height = row_height_for(values, wrap_cols)


def _layout(sheet, widths):
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(widths))}{max(sheet.max_row, 1)}"


def _write_table(workbook, title, headers, rows, caps, wrap_cols, progress=None, status_marks=None):
    if workbook.sheetnames == ["Sheet"]:
        sheet = workbook.active
        sheet.title = title[:31]
    else:
        sheet = workbook.create_sheet(title[:31])
    sheet.append(headers)
    _style_header(sheet)
    widths = fit_column_widths(headers, rows, caps)
    total = len(rows)
    for index, values in enumerate(rows, start=1):
        mark = status_marks[index - 1] if status_marks else None
        row_idx = index + 1
        sheet.append(values)
        _apply_row(sheet, row_idx, values, wrap_cols, status_mark=mark)
        if progress and (index == 1 or index == total or index % 500 == 0):
            progress(title[:31], index, total)
    _layout(sheet, widths)
    return sheet


def write_report(path, lines, outcomes, vouchers=None, progress=None):
    """Write Job Cards + Vouchers + status sheets. `lines` is ignored (no Summary sheet)."""
    vouchers = vouchers or []
    workbook = Workbook()

    def note(label, done=None, total=None):
        if progress:
            progress(label, done, total)

    job_rows = [_job_cells(outcome) for outcome in outcomes]
    job_marks = [outcome.mark for outcome in outcomes]
    note("Job Cards", 0, len(job_rows))
    _write_table(
        workbook,
        "Job Cards",
        JOB_HEADERS,
        job_rows,
        JOB_WIDTH_CAPS,
        JOB_WRAP_COLS,
        progress=note,
        status_marks=job_marks,
    )

    voucher_rows = [_voucher_cells(row) for row in vouchers]
    note("Vouchers", 0, len(voucher_rows))
    _write_table(
        workbook,
        "Vouchers",
        VOUCHER_HEADERS,
        voucher_rows,
        VOUCHER_WIDTH_CAPS,
        VOUCHER_WRAP_COLS,
        progress=note,
    )

    for title, mark in (
        (ADDED, ADDED),
        (REMOVED, REMOVED),
        (CHECK, CHECK),
        (KEEP, KEEP),
    ):
        subset = [outcome for outcome in outcomes if outcome.mark == mark]
        rows = [_job_cells(outcome) for outcome in subset]
        marks = [outcome.mark for outcome in subset]
        note(title[:31])
        _write_table(
            workbook,
            title,
            JOB_HEADERS,
            rows,
            JOB_WIDTH_CAPS,
            JOB_WRAP_COLS,
            progress=note,
            status_marks=marks,
        )

    note("Saving file")
    workbook.save(path)
    return path
