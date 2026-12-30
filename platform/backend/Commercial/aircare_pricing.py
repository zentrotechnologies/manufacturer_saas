"""Version 1 per-unit rates. The legacy fixed-charge calculation stays separate."""
from decimal import Decimal, ROUND_HALF_UP

SCOPE_TEXT = 'Client Scope or Extra at actual'


def money(value):
    return value.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


def calculate(line):
    details = line['aircare_details']
    external = details['scope'] == 'client'
    quantity = Decimal(str(line['quantity']))
    discount = Decimal(str(line['discount_percent']))
    gst = Decimal(str(line['tax_percent']))

    def component(rate):
        gross = money(quantity * Decimal(str(rate))) if not external else Decimal('0.00')
        deduction = money(gross * discount / 100)
        basic = gross - deduction
        tax = money(basic * gst / 100)
        return dict(gross=gross, discount=deduction, basic=basic, tax=tax, total=basic + tax)

    return component(line['unit_price']), component(details['installation_rate'])


def summary(items):
    pairs = [calculate(line) for line in items]
    def amounts(key, rows):
        return [sum(side[key] for side in column) for column in zip(*rows)]

    yield 'Gross amount', amounts('gross', pairs)
    yield 'Discount', amounts('discount', pairs)
    yield 'Basic amount', amounts('basic', pairs)
    groups = {}
    for line, pair in zip(items, pairs):
        if line['aircare_details']['scope'] != 'client':
            groups.setdefault(Decimal(str(line['tax_percent'])), []).append(pair)
    for rate, group in sorted(groups.items()):
        yield f'GST @ {rate.normalize():f}%', amounts('tax', group)
    yield 'Amount with GST', amounts('total', pairs)


def offer_rows(items, number):
    """Shared columns for PDF and email. Return the first pricing column for scope spans."""
    machine = any(i['aircare_details']['machine'] for i in items)
    discount = any(Decimal(str(i['discount_percent'])) for i in items)
    installation = any(Decimal(i['aircare_details']['installation_rate']) for i in items)
    headers = ['Sr. No.']
    if machine:
        headers.extend(['Model', 'CMH', 'Flow'])
    headers.extend(['Description / Specification', 'HSN / SAC Code', 'Qty', 'Unit'])
    start = len(headers)
    headers.extend(['Supply Rate', 'Supply Amount'])
    if discount:
        headers.append('Discount')
    if installation:
        headers.extend(['I & C Rate', 'I & C Amount'])
    rows = []
    for index, item in enumerate(items, 1):
        info = item['aircare_details']
        row = [index]
        if machine:
            row.extend([info['model'], info['cmh'], info['flow']] if info['machine'] else ['', '', ''])
        row.extend(['\n'.join(filter(None, (item['description'], item.get('specifications')))),
                    item.get('hsn_code', ''), item['quantity'], item['unit']])
        if info['scope'] == 'client':
            row.extend([SCOPE_TEXT] + [''] * (len(headers) - start - 1))
        else:
            supply, ic = calculate(item)
            row.extend([number(item['unit_price']), number(supply['gross'])])
            if discount:
                row.append(str(item['discount_percent']) + '%')
            if installation:
                row.extend([number(info['installation_rate']), number(ic['gross'])])
        rows.append(row)
    return headers, rows, start
