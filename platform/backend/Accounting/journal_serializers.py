from rest_framework import serializers
from .serializers import ConfigurationInput
from .validation import accounting_date,balanced_lines


class JournalInput(ConfigurationInput):
    reason=serializers.CharField(max_length=2000,required=False,allow_blank=True,default='')
    active=None
    book_id=serializers.IntegerField(min_value=1,max_value=9223372036854775807)
    financial_year_id=serializers.IntegerField(min_value=1,max_value=9223372036854775807)
    reference=serializers.CharField(min_length=3,max_length=80)
    entry_date=serializers.CharField(max_length=10)
    narration=serializers.CharField(min_length=10,max_length=4000)
    client_request_id=serializers.UUIDField()
    lines=serializers.ListField(min_length=2,max_length=500)

    def validate_entry_date(self,value):return accounting_date(value,'entry_date')

    def validate_lines(self,values):
        # Keep only wire fields here; service independently repeats exact balancing.
        lines,_=balanced_lines(values)
        return [{key:value for key,value in line.items() if key!='position'} for line in lines]
