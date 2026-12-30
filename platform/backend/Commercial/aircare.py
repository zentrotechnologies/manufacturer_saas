"""Aircare's enquiry classification vocabulary (independent of workflow status)."""
from django.db.models import Max, Q
from django.utils import timezone
from rest_framework import serializers


ENQUIRY_CHOICES = {
    'principal': ['Ecoair', 'ACSSIPL', 'Oxycom'],
    'product_group': ['Duct - regular', 'Special Project', 'DEC', 'IDEC', 'IEC', 'HVLS', 'Ecoair cooler', 'Exhaust fans', 'Trading', 'Air conditioning', 'Contracting', 'Turn key Project', 'Cooler Project'],
    'priority': ['High', 'Medium', 'Low'],
    'stages': ['Preliminary discussions', 'Technical discussion', 'Budgetary proposal', 'Detailed proposal', 'Negotiation', 'Finalization'],
    'probability': ['10', '20', '30', '50', '70', '80', '90', '100'],
    'region': ['North', 'East', 'West', 'South'],
    'opportunity_status': ['Active', 'Won', 'Lost', 'Dropped', 'In active', 'Hold', 'Regret'],
    'sales_channel_source': ['Direct', 'Consultant', 'Agent', 'Website', 'India Mart', 'Trade India', 'Contractor'],
    'segment': ['Agriculture', 'Automobile', 'Auto Ancillary', 'Chemical', 'Commercial', 'Engineering', 'FMCG', 'Food & Beverages', 'Pharma', 'Print & Packaging', 'Tyre', 'Textile', 'Hospitals', 'Hospitality', 'Solar', 'Aviation', 'Power plant', 'Railways', 'Aerospaces'],
    'application': ['Building cooling', 'Compressor inlet cooling', 'Dining area cooling', 'Factory shed cooling', 'Kitchen area cooling', 'Marriage hall cooling', 'Banquet hall cooling', 'Office cooling', 'Packaging area cooling', 'Panel room cooling', 'People assembly area cooling', 'Production area cooling', 'Spot cooling', 'Warehouse cooling', 'Laboratory cooling', 'Positive pressure system'],
}


# Key order is the register display order.
REGISTER = {
    'reference': 'Opp. Number', 'document_date': 'Opp. Date', 'year': 'Year', 'month': 'Month',
    'customer_name': 'Customer', 'contact_person': "Customer's Contact Person",
    'customer_phone': "Customer's Contact Number", 'customer_email': "Customer's Contact E-mail",
    'customer_location': 'Customer Location', 'project': 'Project / End User Name',
    'project_location': 'Project Location', 'consultant': 'Consultant', 'employee': 'Employee',
    'principal': 'Principal', 'product_group': 'Product Group', 'priority': 'Priority',
    'stages': 'Stage', 'probability': 'Probability', 'capacity': 'Description / Machine Capacity',
    'qty': 'Qty', 'estimated_value': 'Estimated Value (Rs.)', 'close_date': 'Estimated Close Date',
    'invoicing_date': 'Estimated Invoicing Date', 'situation': 'Current Situation',
    'region': 'Region', 'opportunity_status': 'Opportunity Status',
    'sales_channel_source': 'Sales Channel', 'segment': 'Segment', 'application': 'Application',
    'quote_sent': 'Quote Sent On Date', 'competitor': 'Competitor Name',
    'competitor_price': 'Competitor Price', 'country': 'Country',
}
EXTRA_FIELDS = {
    'customer_location': 'text', 'project': 'text', 'project_location': 'text',
    'consultant': 'text', 'employee': 'text', 'capacity': 'text', 'qty': 'number',
    'estimated_value': 'number', 'close_date': 'date', 'invoicing_date': 'date',
    'situation': 'text', 'competitor': 'text', 'competitor_price': 'number', 'country': 'text',
}


def validate_details(value):
    cleaned = {}
    for key, raw in value.items():
        if key in ENQUIRY_CHOICES and isinstance(raw, str) and (not raw or raw in ENQUIRY_CHOICES[key]):
            cleaned[key] = raw
        elif key in EXTRA_FIELDS:
            if raw == '':
                continue
            field = {'date': serializers.DateField(),
                     'number': serializers.DecimalField(16, 3 if key == 'qty' else 2, min_value=0),
                     'text': serializers.CharField(max_length=300)}[EXTRA_FIELDS[key]]
            try:
                cleaned[key] = str(field.run_validation(raw))
            except serializers.ValidationError as exc:
                raise serializers.ValidationError({key: exc.detail})
        else:
            raise serializers.ValidationError('Choose a listed value for each enquiry classification.')
    return cleaned


def register_queryset(qs, params, search):
    qs = qs.select_related('created_by').prefetch_related('items').annotate(
        last_sent=Max('conversions__email_deliveries__sent_at',
                      filter=Q(conversions__kind='quotation', conversions__email_deliveries__status='sent')))
    if search:
        matches = Q(reference__icontains=search) | Q(customer_name__icontains=search) | Q(subject__icontains=search)
        for key in ('contact_person', 'customer_phone', 'customer_email', 'created_by__username',
                    'items__description', 'items__aircare_details__model', 'items__aircare_details__cmh'):
            matches |= Q(**{key + '__icontains': search})
        for key in (*ENQUIRY_CHOICES, *EXTRA_FIELDS):
            matches |= Q(**{'enquiry_details__' + key + '__icontains': search})
        qs = qs.filter(matches)
    for key in ENQUIRY_CHOICES:
        if params.get(key):
            qs = qs.filter(**{'enquiry_details__' + key: params[key]})
    for key, lookup in [('from', 'gte'), ('to', 'lte')]:
        if params.get(key):
            qs = qs.filter(**{'document_date__' + lookup: serializers.DateField().run_validation(params[key])})
    return qs


def register_values(doc):
    lines = list(doc.items.all())
    priced = [line for line in lines if line.aircare_details.get('scope') != 'client']
    details = doc.enquiry_details
    def describe(line):
        info = line.aircare_details
        return ' '.join(filter(None, [line.description, info.get('model'),
                                      info.get('cmh') and info['cmh'] + ' CMH', info.get('flow')]))

    return {**details, 'year': doc.document_date.year, 'month': doc.document_date.strftime('%B'),
            'contact_person': doc.contact_person, 'customer_phone': doc.customer_phone,
            'customer_email': doc.customer_email, 'employee': details.get('employee') or doc.created_by.username,
            'capacity': details.get('capacity') or ', '.join(map(describe, lines)) or doc.subject,
            'qty': details.get('qty') or (str(sum(line.quantity for line in priced)) if priced else ''),
            'estimated_value': details.get('estimated_value') or (str(doc.total_amount) if lines and doc.currency == 'INR' else ''),
            'quote_sent': timezone.localdate(doc.last_sent) if doc.last_sent else ''}
