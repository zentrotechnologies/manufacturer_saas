"""Aircare's printable offer. Render saved prices, never reprice an approved offer."""
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Flowable, SimpleDocTemplate, Paragraph, Spacer, PageBreak, Table, TableStyle

from .aircare_pricing import offer_rows, summary as pricing_summary, SCOPE_TEXT
from .offer_defaults import OFFER_DEFAULTS
from . import offer_stationery as stationery


PALE = colors.HexColor('#a9c9e4')
WIDTH, HEIGHT = A4


class VerticalValue(Flowable):
    def __init__(self, text):
        super().__init__()
        self.text = text
        self.width = 10
        self.height = 44

    def draw(self):
        self.canv.rotate(90)
        self.canv.setFont('Helvetica-Bold', 8)
        self.canv.drawCentredString(self.height / 2, -8, self.text)


def display_number(value, currency):
    """Group INR amounts in lakhs and crores. Keep non-zero paise."""
    whole, fraction = f'{Decimal(str(value or 0)):.2f}'.split('.')
    if currency == 'INR' and len(whole) > 3:
        prefix = whole[:-3]
        groups = []
        while prefix:
            groups.append(prefix[-2:])
            prefix = prefix[:-2]
        whole = ','.join(reversed(groups)) + ',' + whole[-3:]
    elif currency != 'INR':
        whole = f'{int(whole):,}'
    return whole if fraction == '00' else whole + '.' + fraction


def annexure(document, currency, p, small):
    """Print the saved scope and keep the commercial summary aligned with its columns."""
    items = document['items']
    number = lambda value: display_number(value, currency)
    headers, data, start = offer_rows(items, number)
    desc = headers.index('Description / Specification')
    supply = headers.index('Supply Amount')
    ic = headers.index('I & C Amount') if 'I & C Amount' in headers else None
    widths = {'Sr. No.': 9, 'Model': 13, 'CMH': 9, 'Flow': 9, 'HSN / SAC Code': 14,
              'Qty': 10, 'Unit': 10, 'Supply Rate': 15, 'Supply Amount': 18,
              'Discount': 12, 'I & C Rate': 14, 'I & C Amount': 18}
    widths[headers[desc]] = 184 - sum(widths.get(h, 0) for h in headers)
    body = ParagraphStyle('offer-cell', parent=small, fontSize=8, leading=10)
    center = ParagraphStyle('offer-center', parent=body, alignment=TA_CENTER)
    bold = ParagraphStyle('offer-bold', parent=center, fontName='Helvetica-Bold')
    header = ParagraphStyle('offer-header', parent=bold, fontSize=7.2, leading=9)
    right = ParagraphStyle('offer-amount', parent=body, alignment=TA_RIGHT)
    strong = ParagraphStyle('offer-total', parent=right, fontName='Helvetica-Bold', fontSize=8.5)
    labels = {'Sr. No.': 'Sr. No.', 'HSN / SAC Code': 'HSN /\nSAC Code', 'Supply Rate': 'Supply\nRate',
              'Supply Amount': 'Supply\nAmount', 'I & C Rate': 'I & C\nRate', 'I & C Amount': 'I & C\nAmount'}
    rows = [[p(labels.get(h, h), header) for h in headers],
            [p(document['subject'], bold)] + [''] * (len(headers)-1)]
    style = [('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#9bc2e6')),
             ('BACKGROUND', (0, 1), (-1, 1), colors.HexColor('#ffc000')),
             ('SPAN', (0, 1), (-1, 1)), ('GRID', (0, 0), (-1, -1), .5, colors.black),
             ('BOX', (0, 0), (-1, -1), .85, colors.black),
             ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
             ('LEFTPADDING', (0, 0), (-1, -1), 2), ('RIGHTPADDING', (0, 0), (-1, -1), 2),
             ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 4)]
    for index, (item, row) in enumerate(zip(items, data), 2):
        machine = item['aircare_details']['machine']
        external = row[start] == SCOPE_TEXT
        row[start-2] = format(Decimal(str(item['quantity'])).normalize(), 'f')
        row[start-1] = {'NOS': 'Nos', 'KG': 'Kg', 'SQM': 'Sqm'}.get(item['unit'], item['unit'])
        if item['description'].split() == (item.get('specifications') or '').split():
            row[desc] = item['description']
        text_col = desc if machine else 1
        if text_col != desc:
            style.append(('SPAN', (1, index), (desc, index)))
            row[1], row[desc] = row[desc], ''
        if external:
            style.append(('SPAN', (start, index), (-1, index)))
        cells = []
        for j, value in enumerate(row):
            cell = center
            if j == text_col:
                cell = center if machine else body
            elif machine and 0 < j < desc:
                cell = bold
            elif j >= start and not external:
                cell = right if j in (supply, ic) else center
            if machine and headers[j] in ('CMH', 'Flow') and value and len(value) <= 7 and '\n' not in value:
                cells.append(VerticalValue(value))
            else:
                cells.append(p(value, cell))
        rows.append(cells)

    first_total = len(rows)
    def add_total(label, value, installation=None, highlight=False):
        i = len(rows)
        row = [''] * len(headers)
        row[0] = p(label, strong)
        style.append(('SPAN', (0, i), (supply-1, i)))
        row[supply] = p(number(value), strong)
        if installation is not None and ic is not None:
            row[ic] = p(number(installation), strong)
        elif supply < len(headers)-1:
            style.append(('SPAN', (supply, i), (-1, i)))
        if highlight:
            style.append(('BACKGROUND', (supply, i), (-1, i), colors.yellow))
        rows.append(row)

    amounts = dict(pricing_summary(items))
    if 'Discount' in headers:
        add_total('Gross Amount', *amounts['Gross amount'])
        add_total('Discount', *amounts['Discount'])
    add_total('Basic Amount', *amounts['Basic amount'])
    for label, values in amounts.items():
        if label.startswith('GST @'):
            add_total(label, *values)
    add_total('Basic Total Amount', sum(amounts['Basic amount']), highlight=True)
    if Decimal(str(document['freight_amount'])):
        add_total('Freight / other charge', document['freight_amount'])
    add_total(f'Total amount with GST ({currency})', document['total_amount'])
    # Keep normal summaries together, but allow many distinct tax rates to paginate.
    if len(rows) - first_total <= 12:
        style.append(('NOSPLIT', (0, first_total), (-1, -1)))
    style.extend([('LINEABOVE', (0, first_total), (-1, first_total), .9, colors.black),
                  ('NOSPLIT', (0, -2), (-1, -1))])
    return Table(rows, colWidths=[widths[h]*mm for h in headers], repeatRows=2,
                 splitInRow=1, style=TableStyle(style), hAlign='CENTER')


def render_offer(document, company, logo=None):
    """Return a PDF buffer from a saved document snapshot and tenant branding."""
    profile = {**OFFER_DEFAULTS, **(document.get('quotation_details') or {})}
    normal = ParagraphStyle('offer', fontName='Helvetica', fontSize=10, leading=14, spaceAfter=10)
    small = ParagraphStyle('offer-small', parent=normal, fontSize=7, leading=9, spaceAfter=0)
    right = ParagraphStyle('offer-right', parent=small, alignment=TA_RIGHT)
    heading = ParagraphStyle('offer-heading', parent=normal, fontSize=12, leading=16,
                             alignment=TA_CENTER, fontName='Helvetica-Bold', backColor=colors.HexColor('#d5d3d3'), spaceAfter=16)
    subhead = ParagraphStyle('offer-subhead', parent=normal, textColor=colors.HexColor('#153f79'), spaceBefore=10)
    currency = document.get('currency', 'INR')

    def clean(value):
        # Standard PDF fonts cover Latin; escape markup and preserve user line breaks.
        return escape(str(value or '')).replace('\n', '<br/>')

    def p(value, style=normal):
        return Paragraph(clean(value), style)

    def number(value):
        return f'{Decimal(str(value or 0)):,.2f}'

    logo_reader = None
    if logo:
        try:
            logo_reader = ImageReader(BytesIO(logo))
            logo_reader.getSize()
        except (OSError, ValueError):
            logo_reader = None

    if logo_reader is None:
        logo_reader = ImageReader(str(Path(__file__).with_name('aircare_offer_logo.jpg')))

    def page(canvas, doc):
        draft = document.get('status') not in ('issued', 'accepted', 'confirmed')
        stationery.letterhead(canvas, doc, logo_reader, draft)

    flow = stationery.opening(document, company, profile)
    rates = document['items'] and document['items'][0].get('aircare_details')
    if rates:
        annex_title = ParagraphStyle('annex-title', parent=heading, backColor=None, spaceAfter=5)
        offer_title = ParagraphStyle('offer-title', parent=annex_title, textColor=colors.HexColor('#0066aa'),
                                     spaceAfter=9)
        flow += [p('ANNEXURE - I', annex_title),
                 Paragraph('<u>TECHNO-COMMERCIAL OFFER</u>', offer_title)]
        totals = annexure(document, currency, p, small)
    else:
        # Annexure I. Supply/installation are line amounts in this application;
        # do not label them as per-unit rates or multiply them again.
        flow += [p('SCOPE OF WORK', heading), p('Our scope of work for the project is detailed in ANNEXURE I.'),
                 p(document['subject'], subhead)]
        columns = ['Sr.\nNo.', 'Description / specification', 'HSN', 'Qty /\nUnit', 'Unit\nrate',
                   'Supply\namount', 'Installation\namount', 'Line total']
        rows = [[p(label, small) for label in columns]]
        for index, item in enumerate(document['items'], 1):
            description = item['description']
            if item.get('specifications'):
                description += '\n' + item['specifications']
            rows.append([p(index, small), p(description, small), p(item.get('hsn_code'), small),
                         p(f"{item['quantity']}\n{item['unit']}", small), p(number(item['unit_price']), right),
                         p(number(item.get('supply')), right), p(number(item.get('installation')), right),
                         p(number(item['total_amount']), right)])
        widths = [7*mm, 55*mm, 11*mm, 14*mm, 19*mm, 22*mm, 23*mm, 23*mm]
        table = Table(rows, colWidths=widths, repeatRows=1, splitInRow=1, hAlign='CENTER')
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), PALE), ('GRID', (0, 0), (-1, -1), .45, colors.black),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4), ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ]))
        flow += [table, Spacer(1, 5*mm), p(f'All amounts in {currency}. Supply and Installation are added once per line before discount and tax.', small)]
        summary = [
            ('Supply (included in subtotal)', sum(Decimal(str(x.get('supply') or 0)) for x in document['items'])),
            ('Installation (included in subtotal)', sum(Decimal(str(x.get('installation') or 0)) for x in document['items'])),
            ('Basic amount / subtotal', document['subtotal']), ('Discount', document['discount_amount']),
            ('GST / tax', document['tax_amount']), ('Freight / other charge', document['freight_amount']),
            ('TOTAL AMOUNT INCLUDING TAX', document['total_amount']),
        ]
        totals = Table([[p(label, small), p(number(value), right)] for label, value in summary],
                       colWidths=[124*mm, 42*mm], hAlign='RIGHT')
        totals.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), .4, colors.black),
                                   ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#fff06a')),
                                   ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 5)]))
    flow += [totals, PageBreak()] + stationery.exclusions(profile)
    flow += [PageBreak()] + stationery.payment(document, profile, display_number)
    flow += [PageBreak()] + stationery.closing(document, company, profile)
    output = BytesIO()
    pdf = SimpleDocTemplate(output, pagesize=A4, leftMargin=50.66, rightMargin=35.5,
                            topMargin=79, bottomMargin=54,
                            title=f"{company['name']} - {document['reference']}", author=company.get('legal_name') or company['name'])
    pdf.build(flow, onFirstPage=page, onLaterPages=page)
    output.seek(0)
    return output
