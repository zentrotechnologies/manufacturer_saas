"""Aircare's printable offer. Render saved prices, never reprice an approved offer."""
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, Table, TableStyle

from .offer_defaults import OFFER_DEFAULTS


BLUE = colors.HexColor('#416fb1')
PALE = colors.HexColor('#a9c9e4')
WIDTH, HEIGHT = A4


def render_offer(document, company, logo=None):
    """Return a PDF buffer from a saved document snapshot and tenant branding."""
    profile = {**OFFER_DEFAULTS, **(document.get('quotation_details') or {})}
    normal = ParagraphStyle('offer', fontName='Helvetica', fontSize=10, leading=14, spaceAfter=10)
    small = ParagraphStyle('offer-small', parent=normal, fontSize=7, leading=9, spaceAfter=0)
    right = ParagraphStyle('offer-right', parent=small, alignment=TA_RIGHT)
    heading = ParagraphStyle('offer-heading', parent=normal, fontSize=12, leading=16,
                             alignment=TA_CENTER, fontName='Helvetica-Bold', backColor=colors.HexColor('#d5d3d3'), spaceAfter=16)
    subhead = ParagraphStyle('offer-subhead', parent=normal, textColor=colors.HexColor('#153f79'), spaceBefore=10)
    cover = ParagraphStyle('offer-cover', fontName='Times-Italic', fontSize=23, leading=32, alignment=TA_CENTER)
    name = company.get('legal_name') or company['name']
    currency = document.get('currency', 'INR')

    def clean(value):
        # Standard PDF fonts cover Latin; escape markup and preserve user line breaks.
        return escape(str(value or '')).replace('\n', '<br/>')

    def p(value, style=normal):
        return Paragraph(clean(value), style)

    def number(value):
        return f'{Decimal(str(value or 0)):,.2f}'

    def signoff():
        parts = ['Regards,', profile['signatory_name'], profile['signatory_designation'],
                 profile['signatory_phone'] or company.get('contact_phone'), company['name']]
        return [Spacer(1, 12*mm), p('\n'.join(str(x) for x in parts if x))]

    logo_reader = None
    if logo:
        try:
            logo_reader = ImageReader(BytesIO(logo))
            logo_reader.getSize()
        except (OSError, ValueError):
            logo_reader = None

    def page(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(BLUE)
        shape = canvas.beginPath()
        shape.moveTo(0, HEIGHT); shape.lineTo(42*mm, HEIGHT); shape.lineTo(0, HEIGHT-28*mm); shape.close()
        canvas.drawPath(shape, stroke=0, fill=1)
        canvas.setFillColor(colors.HexColor('#b4c6e3'))
        shape = canvas.beginPath()
        shape.moveTo(WIDTH, 0); shape.lineTo(WIDTH-24*mm, 0); shape.lineTo(WIDTH, 33*mm); shape.close()
        canvas.drawPath(shape, stroke=0, fill=1)
        if logo_reader:
            canvas.drawImage(logo_reader, WIDTH-58*mm, HEIGHT-24*mm, width=40*mm, height=15*mm,
                             preserveAspectRatio=True, anchor='c', mask='auto')
        else:
            canvas.setFillColor(colors.HexColor('#087fa6'))
            canvas.setFont('Helvetica-Bold', 20)
            canvas.drawRightString(WIDTH-18*mm, HEIGHT-18*mm, company['name'])
        if doc.page == 1:
            canvas.setStrokeColor(colors.black)
            canvas.setLineWidth(.7)
            canvas.rect(8*mm, 8*mm, WIDTH-16*mm, HEIGHT-16*mm)
        canvas.setStrokeColor(colors.HexColor('#bdbdbd'))
        canvas.setLineWidth(.4)
        canvas.line(18*mm, 13*mm, WIDTH-18*mm, 13*mm)
        canvas.setFont('Helvetica-Oblique', 8)
        canvas.setFillColor(colors.HexColor('#777777'))
        canvas.drawRightString(WIDTH-18*mm, 9*mm, f'{doc.page} | Page')
        if document.get('status') not in ('issued', 'accepted', 'confirmed'):
            canvas.setFont('Helvetica-Bold', 8)
            canvas.setFillColor(colors.HexColor('#a46a15'))
            canvas.drawString(18*mm, 9*mm, 'DRAFT / NOT A CONFIRMED OFFER')
        canvas.restoreState()

    flow = [Spacer(1, 44*mm), p(profile['cover_title'] or f"Offer for {document['subject']}", cover),
            Spacer(1, 12*mm), p(document['customer_name'], cover),
            Spacer(1, 88*mm), p(f"by\n{company['name']}", cover), PageBreak()]

    # Proposal letter.
    flow += [p(f"Date: {document['document_date']}\nReference: {document['reference']}\nRevision: {document.get('revision_number', 1)}"),
             Spacer(1, 5*mm), p('Bill to:', subhead), p(f"{document['customer_name']}\n{document.get('billing_address', '')}"),
             p(f"Kind attention: {document['contact_person']}") if document.get('contact_person') else Spacer(1, 1),
             p('Subject: ' + document['subject'], subhead), p('Dear Sir / Madam,'), p(profile['introduction'])]
    flow += signoff() + [PageBreak()]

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
    flow += [totals, PageBreak(), p('EXCLUSIONS', heading), p(profile['exclusions'])]
    if profile['performance_notes']:
        flow += [Spacer(1, 8*mm), p('PERFORMANCE / TECHNICAL INFORMATION', heading), p(profile['performance_notes'])]

    flow += [PageBreak(), p('PAYMENT TERMS AND DELIVERY SCHEDULE', heading), p('A. Price (ANNEXURE II)', subhead),
             p(document['subject']), p(f"Basic amount: {currency} {number(document['subtotal'])}\n"
                                       f"Discount: {number(document['discount_amount'])}\n"
                                       f"GST / tax: {number(document['tax_amount'])}\n"
                                       f"Freight / other charge: {number(document['freight_amount'])}\n"
                                       f"Total including tax: {currency} {number(document['total_amount'])}"),
             p('B. Price basis', subhead), p(profile['price_basis']),
             p('C. Payment terms', subhead), p(document.get('payment_terms') or 'As agreed in the quotation.'),
             p('D. Delivery', subhead), p(document.get('delivery_terms') or 'As agreed in the quotation.')]
    if document.get('shipping_address'):
        flow += [p('Ship to: ' + document['shipping_address'])]
    if document.get('requested_delivery'):
        flow += [p('Requested delivery: ' + str(document['requested_delivery']))]

    flow += [PageBreak(), p('E. Force majeure', subhead), p(profile['force_majeure']),
             p('F. Warranty', subhead), p(document.get('warranty_terms') or 'Warranty terms are subject to the agreed quotation.'),
             p('G. Validity', subhead), p('Offer valid until: ' + str(document.get('valid_until') or 'Not specified')),
             Spacer(1, 10*mm), p('Purchase order to be in the name of'), p(name, subhead), p(company.get('address', ''))]
    if company.get('gstin'):
        flow += [p('GSTIN: ' + company['gstin'])]
    if profile['bank_details']:
        flow += [Spacer(1, 6*mm), p('BANK DETAILS', subhead), p(profile['bank_details'])]
    flow += signoff()
    output = BytesIO()
    pdf = SimpleDocTemplate(output, pagesize=A4, leftMargin=18*mm, rightMargin=18*mm,
                            topMargin=32*mm, bottomMargin=21*mm,
                            title=f"{company['name']} - {document['reference']}", author=name)
    pdf.build(flow, onFirstPage=page, onLaterPages=page)
    output.seek(0)
    return output
