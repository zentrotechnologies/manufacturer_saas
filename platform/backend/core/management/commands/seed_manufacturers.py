from django.core.management.base import BaseCommand
from core.models import Manufacturer, Workflow

BARGE = ['Enquiry', 'Quotation', 'Sales order', 'Sales order confirmation',
    'Designing / GA drawings', 'Bill of materials', 'Procurement / make planning',
    'Goods receipt / raw inventory', 'Production / material issue',
    'Packaging / finished goods', 'Logistics', 'Delivery']
AIRCARE = ['Enquiry', 'Quotation', 'Sales order', 'Sales order confirmation',
    'Product / project specification', 'Bill of materials', 'Procurement / make planning',
    'Goods receipt / raw inventory', 'Assembly / material issue',
    'Packaging / finished goods', 'Logistics', 'Delivery']

class Command(BaseCommand):
    help = 'Create the two pilot manufacturers and initial workflow templates; no users or business records.'

    def handle(self, *args, **options):
        for slug, name, industry, website, stages in [
            ('barge-cranes', 'Barge Cranes', 'Crane manufacturing', 'https://www.bargecranes.in/', BARGE),
            ('aircare', 'Aircare', 'Cooling and HVAC manufacturing', 'https://aircaressi.com/', AIRCARE),
        ]:
            tenant, _ = Manufacturer.objects.get_or_create(slug=slug,
                defaults={'name': name, 'industry': industry, 'website': website})
            Workflow.objects.get_or_create(manufacturer=tenant, name='Manufacturing', version=1,
                defaults={'stages': stages})
        self.stdout.write(self.style.SUCCESS('Pilot manufacturers and workflows ready.'))
