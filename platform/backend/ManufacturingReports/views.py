from core.permissions import require_capability, member_capabilities
import csv,hashlib,io,json
from decimal import Decimal
from django.core.serializers.json import DjangoJSONEncoder
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied,ValidationError
from core.business_views import membership
from core.common import page
from ManufacturingMasters.models import Item
from ManufacturingSupply.models import Location,Balance
from .models import ExportEvent
from .serializers import Filters,ReorderFilters
from .queries import REPORTS

COLUMNS={
 'reorder':['item_code','item_name','unit','supply_route','quantity','reserved','available','reorder_level','threshold_gap','lead_time_days'],
 'stock':['item_code','item_name','unit','location','lot','opening','incoming','outgoing','closing','quantity','reserved','available','production_held','packing_held','quantity_difference','hold_difference'],
 'ledger':['posted_at','item_code','item_name','unit','location','lot','quantity','balance_after','source_kind','reference','source_key','actor'],
 'wip':['job','job_status','planned_start','item_code','item_name','unit','planned_quantity','warehouse_reserved','issue','returned','consume','scrap','wip_quantity'],
 'shipping':['shipment','shipment_status','order','package','production_job','dispatched_at','item_code','unit','location','lot','dispatched_quantity','accepted','damaged','refused','returned_good','returned_scrap','lost','in_transit','unresolved_returns']}
LABELS={'quantity':'Current on hand','reserved':'Current total holds','opening':'Period opening','closing':'Period closing','incoming':'Period stock in','outgoing':'Period stock out','quantity_difference':'Current ledger difference','hold_difference':'Current hold difference','production_held':'Current production holds','packing_held':'Current packing holds','available':'Current available','issue':'Issued','consume':'Consumed','wip_quantity':'Current material WIP'}
def label(key):return LABELS.get(key,key.replace('_',' ').title())
def normalized(row):return {key:format(value,'.3f') if isinstance(value,Decimal) else value for key,value in row.items()}
def safe_cell(value):
    if isinstance(value,str) and (value.startswith(('\t','\r','\n')) or value.lstrip(' \t\r\n\ufeff').startswith(('=','+','-','@'))):return "'"+value
    return value

class ReportAPI(GenericAPIView):
    def member(self,admin=False):
        member=membership(self.request.user,self.kwargs['tenant'])
        require_capability(member, 'reports', exporting=admin)
        return member
    def selected(self,source):
        name=self.kwargs['report']
        if name not in REPORTS:raise ValidationError('Choose stock, ledger, wip, shipping or reorder.')
        s=(ReorderFilters if name=='reorder' else Filters)(data=source);s.is_valid(raise_exception=True);filters=dict(s.validated_data)
        member=self.member()
        for field,model in [('item',Item),('location',Location),('balance',Balance)]:
            if filters.get(field):get_object_or_404(model,pk=filters[field],manufacturer=member.manufacturer)
        query,mapper,title,help_text=REPORTS[name]
        return member,filters,query(member.manufacturer,filters),mapper,title,help_text
    def get(self,request,**kwargs):
        member,filters,qs,mapper,title,help_text=self.selected(request.query_params)
        result=page(request,qs,lambda obj:normalized(mapper(obj)))
        result.data.update(title=title,description=help_text,columns=[{'key':k,'label':label(k)} for k in COLUMNS[kwargs['report']]],
            filters=filters,generated_at=timezone.now(),timezone=timezone.get_current_timezone_name(),can_export=member_capabilities(member,'reports')['export'])
        result['Cache-Control']='private, no-store';return result

class ExportAPI(ReportAPI):
    def post(self,request,**kwargs):
        member=self.member(True)
        _,filters,qs,mapper,_,_=self.selected(request.data)
        rows=list(qs[:10001])
        if len(rows)>10000:raise ValidationError('This export exceeds 10,000 rows. Narrow the period, item, location or search and try again. No partial export was created.')
        columns=COLUMNS[kwargs['report']];output=io.StringIO(newline='');writer=csv.writer(output)
        writer.writerow([label(key) for key in columns])
        for obj in rows:
            row=mapper(obj);writer.writerow([safe_cell(row.get(key,'')) for key in columns])
        content=('\ufeff'+output.getvalue()).encode('utf-8')
        ExportEvent.objects.create(manufacturer=member.manufacturer,actor=request.user,report=kwargs['report'],
            filters=json.loads(json.dumps({k:v for k,v in filters.items() if k not in ['page','page_size']},cls=DjangoJSONEncoder)),row_count=len(rows),sha256=hashlib.sha256(content).hexdigest())
        result=HttpResponse(content,content_type='text/csv; charset=utf-8')
        result['Content-Disposition']=f'attachment; filename="{member.manufacturer.slug}-{kwargs["report"]}-{timezone.localdate()}.csv"'
        result['Cache-Control']='private, no-store';result['X-Content-Type-Options']='nosniff';return result

class ExportHistoryAPI(ReportAPI):
    def get(self,request,**kwargs):
        member=self.member(True);qs=ExportEvent.objects.filter(manufacturer=member.manufacturer).select_related('actor').order_by('-id')
        return page(request,qs,lambda e:{'id':e.pk,'actor':e.actor.username,'report':e.report,'filters':e.filters,'row_count':e.row_count,'sha256':e.sha256,'created_at':e.created_at})
