"""Aircare offer pages surrounding the line-item annexure."""
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Flowable, Image, KeepTogether, PageBreak,
                                 Paragraph, Spacer, Table, TableStyle)


def face(name, filename, fallback):
    path = Path('C:/Windows/Fonts') / filename
    if not path.is_file():
        return fallback
    pdfmetrics.registerFont(TTFont(name, str(path)))
    return name


FONT = face('OfferArial', 'arial.ttf', 'Helvetica')
BOLD = face('OfferArialBold', 'arialbd.ttf', 'Helvetica-Bold')
ITALIC = face('OfferArialItalic', 'ariali.ttf', 'Helvetica-Oblique')
COVER = face('OfferCambria', 'cambriai.ttf', 'Times-Italic')
SMALL_CAPS = face('OfferCalibri', 'calibrib.ttf', 'Helvetica-Bold')
BLUE = colors.HexColor('#002060')
TEXT = ParagraphStyle('body', fontName=FONT, fontSize=10.08, leading=15, splitLongWords=True)
INDENT = ParagraphStyle('indented', parent=TEXT, leftIndent=15)
SECTION = ParagraphStyle('section', parent=TEXT, textColor=BLUE, fontSize=11.04, keepWithNext=True)
TITLE = ParagraphStyle('title', parent=TEXT, fontName=COVER, fontSize=24, leading=38, alignment=TA_CENTER)
STRIP = ParagraphStyle('strip', parent=TEXT, fontName=SMALL_CAPS, fontSize=12.96, leading=14,
                       backColor=colors.HexColor('#d0cece'), alignment=TA_CENTER, keepWithNext=True)
WIDTH = 497


def text(value):
    return escape(str(value or '').strip()).replace('\n', '<br/>')


def para(value, style=TEXT, **options):
    return Paragraph(text(value), ParagraphStyle('block', parent=style, **options) if options else style)


def strip(label):
    return Paragraph(' '.join(f'<font size="16.08">{word[0]}</font>{word[1:]}'
                              for word in label.split()), STRIP)


def long_date(value):
    if not value:
        return ''
    return date.fromisoformat(str(value)).strftime('%B %d, %Y').replace(' 0', ' ')


class Anchor(Flowable):
    """Leave the reference's white space only when previous content fits."""
    def __init__(self, top, reserve=95):
        super().__init__()
        self.top, self.reserve = top, reserve

    def wrap(self, width, height):
        return width, max(0, min(height-self.reserve, height-(842-60-self.top)))

    def draw(self):
        pass


def letterhead(canvas, doc, logo, draft):
    canvas.saveState()
    canvas.setFillColor(colors.HexColor('#4472c4'))
    path = canvas.beginPath()
    path.moveTo(0, 841.92)
    path.lineTo(115.2, 841.92)
    path.lineTo(71.694, 812.27)
    path.lineTo(0, 762)
    path.close()
    canvas.drawPath(path, fill=1, stroke=0)
    # Layer the translucent corner artwork over the blue wedge.
    canvas.saveState()
    canvas.setBlendMode('Screen')
    canvas.drawImage(str(Path(__file__).with_name('aircare_corner.png')), 0, 761.28, 115.92, 80.64, mask='auto')
    canvas.restoreState()
    path = canvas.beginPath()
    path.moveTo(598.26, 140.83)
    path.curveTo(649.76, 96.655, 660.41, 24.594, 622.05, -20.122)
    path.curveTo(583.69, -64.838, 510.84, -65.275, 459.35, -21.099)
    path.curveTo(544.15, -12.096, 602.26, 55.65, 598.26, 140.83)
    canvas.setFillColor(colors.HexColor('#dae3f3'))
    canvas.setStrokeColor(colors.HexColor('#e7e6e6'))
    canvas.drawPath(path, fill=1, stroke=1)
    canvas.drawImage(logo, 460.56, 784.56, 105.12, 31.68, preserveAspectRatio=True, mask='auto')
    if doc.page == 1:
        canvas.setStrokeColor(colors.black)
        canvas.setLineWidth(.96)
        canvas.rect(24.48, 24.264, 546.46, 793.18)
    canvas.setFillColor(colors.HexColor('#d9d9d9'))
    canvas.rect(55.224, 26.664, 499.15, .48, stroke=0, fill=1)
    canvas.setFillColor(colors.HexColor('#767171'))
    canvas.setFont(ITALIC, 9.12)
    canvas.drawRightString(553, 17.544, f'{doc.page} | P a g e')
    if draft:
        canvas.setFont('Helvetica-Bold', 8)
        canvas.setFillColor(colors.HexColor('#a46a15'))
        canvas.drawString(56, 17.544, 'DRAFT / NOT A CONFIRMED OFFER')
    canvas.restoreState()


def signature(profile, company, letter=False):
    phone = profile['signatory_phone'] or company.get('contact_phone')
    lines = [profile['signatory_name'], profile['signatory_designation'],
             f'Cell: - {phone}' if phone else '']
    if letter or not any(lines):
        lines.append(profile['company_label'] or company['name'])
    return KeepTogether([para('Regards,'), Spacer(1, 18 if letter else 5),
                         para('\n'.join(v for v in lines if v), leading=15 if letter else 12)])


def opening(doc, company, profile):
    details = doc.get('enquiry_details') or {}
    location = details.get('project_location') or details.get('customer_location')
    site = f"at ({doc['customer_name']})" + (f', {location}' if location else '')
    title = profile['cover_title'] or f"Offer for {doc['subject']}\n{site}"
    if profile['cover_title'] and doc['customer_name'] not in title and '\n' not in title:
        title += '\n' + site
    label = profile['company_label'] or company['name']
    reference = doc['reference']
    if doc.get('revision_number', 1) > 1:
        reference += f" / R{doc['revision_number']-1}"
    flow = [Anchor(182), para(title, TITLE), Anchor(601), para('by\n'+label, TITLE), PageBreak(),
            Anchor(114), para(f"Date: {long_date(doc['document_date'])}\nReference: {reference}"),
            Spacer(1, 20), para(doc['customer_name'])]
    address = profile['letter_address'] or doc.get('billing_address') or location
    if address:
        flow.append(para(address, fontName=BOLD))
    if doc.get('contact_person'):
        flow += [Spacer(1, 8), Paragraph(f'<font name="{BOLD}">Kind Attn: -</font>{text(doc["contact_person"])}', TEXT)]
    subject = profile['proposal_subject'] or 'Techno-commercial Proposal for ' + doc['subject']
    flow += [Spacer(1, 30), Paragraph(f'<font name="{BOLD}">Subject: </font> - {text(subject)}', TEXT),
             Spacer(1, 14), para(profile['salutation'] or 'Dear Sir / Madam,')]
    for block in re.split(r'\n\s*\n', profile['introduction']):
        flow += [Spacer(1, 13), para(block)]
    return flow + [Anchor(567), signature(profile, company, True), PageBreak()]


def exclusions(profile):
    flow = [strip('EXCLUSION'), Spacer(1, 10)]
    for line in profile['exclusions'].splitlines():
        if not line.strip():
            continue
        match = re.match(r'^\s*(\d+[.)])\s*(.*)', line)
        flow.append(Paragraph(text(match[2] if match else line),
                              ParagraphStyle('clause', parent=TEXT, leftIndent=31, bulletIndent=14,
                                             leading=23, bulletFontName=FONT, bulletFontSize=10),
                              bulletText=match[1] if match else None))
    if profile['performance_notes'] or profile['performance_chart']=='outlet':
        flow += [Anchor(316, 220), strip('PERFORMANCE CHART'), Spacer(1, 13)]
        if profile['performance_notes']:
            flow.append(para(profile['performance_notes'], leftIndent=3))
        if profile['performance_chart']=='outlet':
            flow += [Spacer(1, 12), Image(str(Path(__file__).with_name('aircare_outlet_chart.jpg')), 429.12, 170.64)]
    return flow


def price_table(doc, profile, number):
    currency = doc.get('currency', 'INR')
    basic = Decimal(str(doc['subtotal'])) - Decimal(str(doc['discount_amount']))
    rates = sorted({Decimal(str(item['tax_percent'])) for item in doc['items']
                    if item.get('tax_percent') is not None and (item.get('aircare_details') or {}).get('scope') != 'client'})
    gst = 'GST' + ('   ' + ', '.join(f'{r.normalize():f}%' for r in rates) if rates else '')
    freight = Decimal(str(doc['freight_amount']))
    transport = number(freight, currency) if freight else profile['transport_terms'] or 'As per Annexure I'
    tax = profile['tax_terms'] or number(doc['tax_amount'], currency)
    heading = ParagraphStyle('price-heading', parent=TEXT, fontName=BOLD, alignment=TA_CENTER)
    rows = [['Sr\nNo.', 'Item Description', f'Price ({currency})'], ['', '', 'AMOUNT'],
            ['1', para(profile['price_description'] or doc['subject'], leading=17),
             para(number(basic, currency)+' /-', heading, fontSize=14, leading=17)],
            ['', 'Transportation till site', para(transport, alignment=TA_CENTER, fontName=ITALIC)],
            ['', gst, para(tax, alignment=TA_CENTER, fontName=ITALIC)]]
    return Table(rows, colWidths=[28, 283, 186], rowHeights=[18, 26, None, None, None],
                 repeatRows=2, splitInRow=1, style=TableStyle([
        ('GRID',(0,0),(-1,-1),.8,colors.black), ('BACKGROUND',(0,0),(-1,1),colors.HexColor('#dae3f3')),
        ('SPAN',(0,0),(0,1)), ('SPAN',(1,0),(1,1)), ('VALIGN',(0,0),(-1,-1),'MIDDLE'),
        ('ALIGN',(0,0),(-1,-1),'CENTER'), ('ALIGN',(1,3),(1,4),'RIGHT'),
        ('FONTNAME',(0,0),(-1,1),BOLD), ('FONTNAME',(0,2),(-1,-1),FONT),
        ('TOPPADDING',(0,2),(-1,2),4), ('BOTTOMPADDING',(0,2),(-1,2),4),
        ('TOPPADDING',(0,3),(-1,-1),0), ('BOTTOMPADDING',(0,3),(-1,-1),0),
    ]))


def payment(doc, profile, number):
    flow = [strip('PAYMENT TERM AND DELIVERY SCHEDULE'), Spacer(1, 15),
            para('A. Price (ANNEXURE – II)', SECTION), Spacer(1, 12), price_table(doc, profile, number),
            Spacer(1, 10), para('B. Price basis:', SECTION)]
    for block in re.split(r'\n\s*\n', profile['price_basis']):
        flow += [Spacer(1, 11), para(block)]
    flow += [Spacer(1, 16), para('C. Payment term:', SECTION)]
    terms = doc.get('payment_terms') or 'As agreed in the quotation.'
    parts = re.split(r'(?i)\b(Supply|Installation)\s*:\s*(?:-\s*)*', terms)
    if parts[0].strip():
        flow += [Spacer(1, 12), para(parts[0], INDENT)]
    for title, value in zip(parts[1::2], parts[2::2]):
        flow += [Spacer(1, 15), para(title+': -', SECTION, leftIndent=15),
                 para('-     '+value.strip(), INDENT)]
    flow += [Spacer(1, 25), para('D. Delivery', SECTION)]
    delivery = doc.get('delivery_terms') or 'As agreed in the quotation.'
    for block in re.split(r'\n+|(?<=\.)\s+(?=Delivery is subject|Civil, electrical)', delivery):
        flow += [para(block, INDENT), Spacer(1, 6)]
    if doc.get('shipping_address'):
        flow.append(para('Ship to: '+doc['shipping_address'], INDENT))
    if doc.get('requested_delivery'):
        flow.append(para('Requested delivery: '+long_date(doc['requested_delivery']), INDENT))
    return flow


def closing(doc, company, profile):
    name = profile['po_name'] or company.get('legal_name') or company['name']
    address = profile['po_address'] or company.get('address')
    expiry = long_date(doc.get('valid_until'))
    validity = ('Our offer and rates are valid until '+expiry+'.' if expiry else 'Offer validity to be confirmed.')
    if profile['validity_terms'] and expiry:
        validity += ' '+profile['validity_terms']
    force = profile['force_majeure'].replace('{company}', name)
    flow = [para('E. Force majeure', SECTION), para(force, INDENT), Spacer(1, 27),
            para('F. Warranty', SECTION), para(doc.get('warranty_terms') or 'As agreed in the quotation.', INDENT),
            Spacer(1, 15), para('G. Validity', SECTION), para(validity, INDENT),
            Spacer(1, 42), para('Purchase Order to be on the name of', INDENT, keepWithNext=True),
            Spacer(1, 30), para(name.upper(), INDENT, fontName=BOLD, textColor=BLUE)]
    if address:
        flow.append(para(address, INDENT))
    if company.get('gstin'):
        flow.append(para('GSTIN: '+company['gstin'], INDENT))
    if profile['bank_details'].strip():
        flow += [Spacer(1, 29), para('BANK DETAILS:', INDENT, fontName=BOLD, keepWithNext=True)]
        bank = []
        for line in profile['bank_details'].splitlines():
            key, sep, value = line.partition(':')
            if sep:
                bank.append([para(key+':'), para(value)])
            elif line.strip():
                bank.append([para(line), ''])
        flow.append(Table(bank, colWidths=[130, 337], splitInRow=1, style=TableStyle([
            ('VALIGN',(0,0),(-1,-1),'TOP'), ('TOPPADDING',(0,0),(-1,-1),0),
            ('BOTTOMPADDING',(0,0),(-1,-1),0), ('LEFTPADDING',(0,0),(-1,-1),0),
            *[('SPAN',(0,i),(1,i)) for i, row in enumerate(bank) if row[1]=='']
        ])))
    return flow + [Spacer(1, 24), signature(profile, company)]
