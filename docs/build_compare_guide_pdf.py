"""Build the Aryabhangy Compare user guide PDF."""

from pathlib import Path

from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    KeepTogether,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

FONT_DIR = Path(r"C:\Windows\Fonts")
pdfmetrics.registerFont(TTFont("TimesNewRoman", str(FONT_DIR / "times.ttf")))
pdfmetrics.registerFont(TTFont("TimesNewRoman-Bold", str(FONT_DIR / "timesbd.ttf")))
pdfmetrics.registerFontFamily(
    "TimesNewRoman",
    normal="TimesNewRoman",
    bold="TimesNewRoman-Bold",
    italic="TimesNewRoman",
    boldItalic="TimesNewRoman-Bold",
)

OUT = Path(__file__).resolve().parent / "Reconix_User_Guide_3.2.0.pdf"

PAGE_W, PAGE_H = A4
LEFT = 20 * mm
RIGHT = 20 * mm
TOP = 18 * mm
BOTTOM = 16 * mm
CONTENT_W = PAGE_W - LEFT - RIGHT


def styles():
    base = dict(fontName="TimesNewRoman", textColor="black", alignment=TA_LEFT)
    return {
        "title": ParagraphStyle(
            "title",
            fontName="TimesNewRoman-Bold",
            fontSize=14,
            leading=18,
            alignment=TA_CENTER,
            textColor="black",
            spaceAfter=2,
        ),
        "version": ParagraphStyle(
            "version",
            fontName="TimesNewRoman",
            fontSize=12,
            leading=16,
            alignment=TA_CENTER,
            textColor="black",
            spaceAfter=12,
        ),
        "body": ParagraphStyle(
            "body",
            **base,
            fontSize=12,
            leading=16,
            spaceAfter=8,
        ),
        "heading": ParagraphStyle(
            "heading",
            fontName="TimesNewRoman-Bold",
            fontSize=14,
            leading=18,
            textColor="black",
            spaceBefore=12,
            spaceAfter=6,
            keepWithNext=True,
        ),
        "subhead": ParagraphStyle(
            "subhead",
            fontName="TimesNewRoman-Bold",
            fontSize=12,
            leading=16,
            textColor="black",
            spaceBefore=8,
            spaceAfter=4,
            keepWithNext=True,
        ),
        "label": ParagraphStyle(
            "label",
            fontName="TimesNewRoman",
            fontSize=12,
            leading=16,
            alignment=TA_RIGHT,
            textColor="black",
            spaceAfter=0,
        ),
        "item": ParagraphStyle(
            "item",
            **base,
            fontSize=12,
            leading=16,
            spaceAfter=0,
        ),
        "after_list": ParagraphStyle(
            "after_list",
            **base,
            fontSize=12,
            leading=16,
            spaceBefore=6,
            spaceAfter=8,
        ),
        "cell": ParagraphStyle(
            "cell",
            **base,
            fontSize=12,
            leading=15,
            spaceAfter=0,
        ),
        "cell_head": ParagraphStyle(
            "cell_head",
            fontName="TimesNewRoman-Bold",
            fontSize=12,
            leading=15,
            textColor="black",
            spaceAfter=0,
        ),
        "footer": ParagraphStyle(
            "footer",
            fontName="TimesNewRoman",
            fontSize=12,
            leading=14,
            alignment=TA_CENTER,
            textColor="black",
        ),
    }


S = styles()


def P(text, style="body"):
    return Paragraph(text, S[style])


def _label_list(pairs, label_width):
    rows = [[P(label, "label"), P(text, "item")] for label, text in pairs]
    table = Table(rows, colWidths=[label_width, CONTENT_W - label_width])
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (0, 0), (0, -1), "RIGHT"),
                ("LEFTPADDING", (0, 0), (0, -1), 0),
                ("RIGHTPADDING", (0, 0), (0, -1), 6),
                ("LEFTPADDING", (1, 0), (1, -1), 0),
                ("RIGHTPADDING", (1, 0), (1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return [table]


def numbered(items):
    return _label_list([(f"{number}.", text) for number, text in enumerate(items, start=1)], 8 * mm)


def cards(items):
    return _label_list([("•", text) for text in items], 6 * mm)


def reason_table():
    header = [
        P("Reason", "cell_head"),
        P("What it means", "cell_head"),
        P("What to do", "cell_head"),
    ]
    rows_src = [
        (
            "Total differs",
            "On the Tally bill, labour, spares, and GST do not add up to the total (more than a small rounding).",
            "Write all skips this row. Open it, check the bill in Tally, then use <b>Write this card</b> only if the figures are right.",
        ),
        (
            "Bill number differs",
            "Job card and vehicle match, but Bill # on the Tracksheet and in Tally are different.",
            "Check both numbers. New compares with only Bill # or amount differences usually land in <b>Add to track</b>. Older saved runs may still show this filter.",
        ),
        (
            "Vehicle number differs",
            "The job card matches, but the vehicle on the Tracksheet and the vehicle in Tally are different.",
            "Check both numbers. If the Tracksheet vehicle is correct, click <b>Write this card</b>. The write keeps the Tracksheet vehicle and uses the Hirise bill figures. "
            "Write all also includes a near match (one or two characters off) on the same day.",
        ),
        (
            "In Tally, not on the Tracksheet",
            "Tally has this bill, and the Tracksheet has no matching job card row.",
            "There is usually no <b>Write</b> button. The app does not create a new job card. Check it on the Tracksheet first. "
            "If a <b>Possible match</b> line is shown, Write can be offered for that suggested card.",
        ),
        (
            "Service bill not assigned",
            "A service bill could not be joined to one Hirise job. It joins when its date falls between the job card date "
            "and 10 days after the Hirise bill, and only one job covers that date.",
            "Look at the bills in Tally. Write all will not pick one.",
        ),
        (
            "Same job card, two vehicles",
            "One job card number is used for different vehicles.",
            "Check which vehicle is correct before writing.",
        ),
        (
            "Duplicate on the Tracksheet",
            "The same job card and vehicle appear more than once on the Tracksheet.",
            "Check the duplicate rows before writing.",
        ),
        (
            "Job Card incomplete",
            "The Tracksheet row is missing a job card number or a vehicle number.",
            "Nothing is written. Write is off for this row.",
        ),
        (
            "Tally bill incomplete",
            "The Tally bill is missing a job card number or a vehicle number.",
            "A bill that already has a job card can still be written. A bill with no job card cannot.",
        ),
        (
            "Zero bill",
            "Labour, spares, and the total are all 0.",
            "Nothing is written. Write is off for this row.",
        ),
        (
            "Ledger not in the list",
            "A ledger on the bill is not in the shared list, the ledger list could not be read, or a word is not a VAS option.",
            "Fix the list or the bill when Write is off. If the remark only says the word is not a VAS option, "
            "you can still use <b>Write this card</b> and choose the VAS word.",
        ),
        (
            "VAS needs review",
            "A VAS word is on the Tracksheet and no bill carries that ledger, or the plain and Outside words were not swapped.",
            "Look at the word, then use <b>Write this card</b> if you want to save the compare VAS.",
        ),
    ]
    data = [header]
    for reason, meaning, action in rows_src:
        data.append([P(reason, "cell"), P(meaning, "cell"), P(action, "cell")])

    reason_w = 38 * mm
    meaning_w = 58 * mm
    action_w = CONTENT_W - reason_w - meaning_w
    table = Table(
        data,
        colWidths=[reason_w, meaning_w, action_w],
        repeatRows=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "TimesNewRoman-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), "TimesNewRoman"),
                ("FONTSIZE", (0, 0), (-1, -1), 12),
                ("BACKGROUND", (0, 0), (-1, 0), "#F2F2F2"),
                ("TEXTCOLOR", (0, 0), (-1, -1), "black"),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("GRID", (0, 0), (-1, -1), 0.4, "black"),
            ]
        )
    )
    return table


def story():
    flow = [
        P("Reconix — user guide", "title"),
        P("Version 3.2.0", "version"),
        P(
            "Reconix compares Tally bills with the Tracksheet and can write matching figures when saving "
            "is allowed. Install with <b>Reconix-Setup-3.2.0.exe</b>. Do these steps in order the first time. "
            "After that, Tally’s ODBC setting stays. Each day: open Tally, check Settings if needed, then compare."
        ),
        P("1. Turn on Tally’s ODBC connection", "heading"),
        P("The app reads bills from Tally on this computer. Tally must allow that connection."),
        *numbered(
            [
                "Open Tally and load the company.",
                "Open <b>Settings</b>, then <b>Connectivity</b>.",
                "Set <b>Tally is acting as</b> to <b>Both</b>.",
                "Set <b>ODBC</b> to <b>Yes</b>.",
                "Note the port number. The usual number is <b>9000</b>. Use the number shown on that screen.",
                "Accept the settings.",
                "Close Tally completely and open it again. Load the same company.",
            ]
        ),
        P("Leave that company open while you compare.", "after_list"),
        P("2. Choose which Tracksheet", "heading"),
        P(
            "In Settings, the <b>Website</b> address chooses where the app reads and writes."
        ),
        *cards(
            [
                "<b>Demo Tracksheet</b> (https://aryabhangytracksheetdemo.vercel.app/). "
                "Use for practice. Before a demo compare, open that site in the browser, click "
                "<b>Get new job cards</b>, and wait until the cards have come in. "
                "With <b>Allow saving on the Tracksheet</b> on, Write saves to the demo.",
                "<b>Original Tracksheet</b> (https://track.aryabhangymotors.com). "
                "Reads the live Job Cards and claim vouchers. "
                "With <b>Allow saving on the Tracksheet</b> on, Write can update the live site "
                "when your install is set up for it. Use the demo first while you learn the steps.",
            ]
        ),
        Spacer(1, 6),
        P("3. Set up the app", "heading"),
        P("Open <b>Reconix</b>. Go to <b>Settings</b>."),
        *numbered(
            [
                "<b>Tally port.</b> Type the same port number you set in Tally. If Tally shows 9000, type 9000.",
                "<b>Website.</b> Type the demo address for practice, or the original Tracksheet address for live work.",
                "Click <b>Check connection</b>. Tally should show online, with the company name that is open. "
                "The website should answer, and saving should turn on when the site allows it.",
                "<b>Tracksheet branch.</b> With that company still open in Tally, choose the matching "
                "Tracksheet branch (Aluva, Paravur, Bigwing Aluva, and so on) and click <b>Save link</b>. "
                "Confirm the question. If that branch is already linked to another company, a warning "
                "appears; click <b>Link anyway</b> only if you mean it. "
                "Do this once for each company. Compare uses this link, not the company name spelling. "
                "Linked companies are listed under <b>Saved links</b>; click the red x to remove one.",
                "Turn on <b>Allow saving on the Tracksheet</b>. Write stays off until this switch is on. "
                "Saving fills Bill #, Labour, Spares, Total, and VAS. On the demo it also fills Bill Date and "
                "Tally Checked.",
                "Click <b>Select voucher types</b>. Tick <b>Hirise Invoice Service</b> (job-card bill) and "
                "<b>SERVICE BILL -GST</b> (or the service names this company uses). "
                "For claim work, also tick <b>Claim Bill-Parts</b> and <b>Claim Bill-Labour</b>. Click <b>Save</b>.",
                "Open <b>VAS Ledger</b>. This shared list maps each Tally VAS ledger name to the Tracksheet "
                "VAS word (for example Chain Lube). Refresh if the list is empty. A change here applies for "
                "every branch.",
            ]
        ),
        P("4. Run a compare", "heading"),
        P("Go to the home page. Tally must still be open on the same company."),
        *numbered(
            [
                "<b>Branch.</b> Choose the branch that matches the company open in Tally.",
                "<b>From</b> and <b>To.</b> Choose the date range. The range must be <b>31 days or fewer</b>.",
                "Click <b>Run compare</b>. Wait until it finishes. If Tally shows Not responding, wait. "
                "Do not close Tally, and do not start a second compare.",
            ]
        ),
        P("When it finishes you see these cards:", "after_list"),
        *cards(
            [
                "<b>Add to track.</b> The job card and the vehicle match, and at least one of Bill #, "
                "Labour, Spares, Total, or VAS is different. These rows are ready to write. "
                "The figures shown are from Tally.",
                "<b>No change.</b> Bill #, Labour, Spares, Total, and VAS already match. "
                "Leave these rows as they are.",
                "<b>Check manually.</b> The app will not decide. Open these and look at them.",
                "<b>Removed from sheet.</b> This card appears only when the count is more than zero. "
                "The Tracksheet has that job card in these dates, and Tally did not return a matching bill. "
                "Nothing is deleted.",
                "<b>Claim bills.</b> Insurer claim vouchers (Parts / Labour) for the same dates. "
                "Handled separately from job cards.",
            ]
        ),
        P("Click a card to open that list.", "after_list"),
        P(
            "Labour and Spares are <b>excl. GST</b> (before tax). Total is <b>incl. GST</b>. "
            "The Claim bills table and its footer totals show the same labels.",
            "after_list",
        ),
        P("What a written job-card row contains", "subhead"),
        *cards(
            [
                "<b>Bill #.</b> Last 4 digits of the Hirise bill. Example: KL10000126005973 becomes 5973. "
                "A service bill number is not written into Bill #.",
                "<b>Labour</b> and <b>Spares.</b> Amounts before GST.",
                "<b>Total.</b> Amount with GST.",
                "<b>Service bill.</b> Added to the Hirise job when its date is between the job card date "
                "and 10 days after the Hirise bill, and only one job covers that date. "
                "Parts go to Spares. Labour charges go to Labour. GST is left out.",
                "<b>VAS.</b> A mapped word from the VAS Ledger list (for example AMC, Chain Lube, Teflon). "
                "Paid Service is labour, not a VAS word. Write saves the compare VAS. "
                "An empty compare VAS clears the VAS field.",
                "<b>Items.</b> Stock lines from the Hirise bill, shown in the app one line each. "
                "Write does not change Items on the Tracksheet card.",
            ]
        ),
        P("5. Write job cards", "heading"),
        P("Write every Added row", "subhead"),
        P(
            "On the finished compare, click <b>Write all</b>. The number on the button is how many "
            "rows will be written. That includes every <b>Add to track</b> row that has a job card "
            "and is not already Written / Saved, and also some <b>Check manually</b> rows where the "
            "vehicle number is only off by a character or two."
        ),
        P(
            "Write all skips No change, Removed from sheet, other Check manually rows, and claim bills."
        ),
        P("Write one job card", "subhead"),
        P(
            "Open <b>Add to track</b>. Find the job card. Under the job card number, click <b>Write</b>. "
            "That one card is saved on the Tracksheet website (the address set in Settings). "
            "The row then shows <b>Written</b>."
        ),
        P(
            "<b>Written</b> for that compare stays after you close and reopen the app, when you open the "
            "<b>same</b> history run. A <b>new</b> compare on the same dates is a new run, so Write starts "
            "again. Writing again updates the same Tracksheet row; it does not create a duplicate job card."
        ),
        P("6. Claim bills", "heading"),
        P(
            "Open <b>History</b> for the finished run, or the <b>Claim bills</b> card. You see voucher number, "
            "date, type, insurer, Labour (excl. GST), Spares (excl. GST), status, and Write."
        ),
        *numbered(
            [
                "Turn on Allow saving and use the demo or original website, as for job cards.",
                "Click <b>Write</b> on one claim, or <b>Write all claims</b> for the pending ones.",
                "Claims are saved to the Tracksheet <b>Tally Vouchers</b> list.",
                "Written claims keep that label on the same history run after restart.",
            ]
        ),
        KeepTogether(
            [
                P("7. Check manually", "heading"),
                P(
                    "Click <b>Review manual checks</b>, or click the <b>Check manually</b> card. Each row shows the "
                    "Tracksheet on one side and the Tally bill on the other, and a short reason."
                ),
                reason_table(),
            ]
        ),
        Spacer(1, 8),
        P(
            "On a Check row that has a job card, <b>Write this card</b> (or <b>Write Tally values to Tracksheet</b>) "
            "saves that one card when Write is offered. "
            "A row marked <b>In Tally, not on the Tracksheet</b> stays on Check manually and has no Write, "
            "unless a <b>Possible match</b> is shown."
        ),
        P("8. History", "heading"),
        P(
            "Open <b>History</b> to reopen a past compare for the same company and dates, export Excel, "
            "or delete a run. Delete removes the saved compare from this PC only. The Tracksheet is not changed."
        ),
        P("9. Run from last", "heading"),
        P(
            "The first compare for a branch is always manual: you choose From and To, then <b>Run compare</b>."
        ),
        P(
            "After that compare is saved, <b>Run from last</b> continues the same company and the same branch. "
            "It sets From to the day after the last saved To date, and To to today, then runs the compare. "
            "The range still must stay within 31 days."
        ),
        P(
            "Example: the last saved Angamally compare ended on 31 Oct. Run from last reads 1 Nov through today. "
            "It only reads. Click <b>Write all</b>, or <b>Write</b> on one job card or claim, when you want "
            "those figures on the Tracksheet website."
        ),
        P("10. One Tally window", "heading"),
        P(
            "While the app is in use, keep one Tally window open, with the company loaded. Close any other "
            "Tally window on this computer before <b>Check connection</b>, <b>Run compare</b>, or <b>Run from last</b>."
        ),
    ]
    return flow


def draw_page(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColorRGB(0, 0, 0)
    canvas.setLineWidth(0.4)
    y = 11 * mm
    canvas.line(LEFT, y + 4 * mm, PAGE_W - RIGHT, y + 4 * mm)
    canvas.setFont("TimesNewRoman", 12)
    canvas.drawCentredString(PAGE_W / 2, y, f"{doc.page}")
    canvas.restoreState()


def main():
    doc = BaseDocTemplate(
        str(OUT),
        pagesize=A4,
        leftMargin=LEFT,
        rightMargin=RIGHT,
        topMargin=TOP,
        bottomMargin=BOTTOM,
        title="Reconix — user guide",
        author="Arya Bhangy Motors",
    )
    frame = Frame(LEFT, BOTTOM, CONTENT_W, PAGE_H - TOP - BOTTOM, showBoundary=0)
    doc.addPageTemplates([PageTemplate(id="guide", frames=[frame], onPage=draw_page)])
    doc.build(story())
    print(OUT)


if __name__ == "__main__":
    main()
