"""Exact journal arithmetic; no tax, valuation or source-document posting policy."""
from datetime import date
from decimal import Decimal,InvalidOperation,localcontext
import re
from rest_framework.exceptions import ValidationError

MAX_AMOUNT=Decimal('9999999999999999.99')
CENT=Decimal('.01')
BASE_CURRENCY='INR'


def accounting_date(value,field):
    try:
        if type(value) is date:
            parsed=value
        elif isinstance(value,str) and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',value):
            parsed=date.fromisoformat(value)
        else:
            raise ValueError()
        if not 1900<=parsed.year<=9998:raise ValueError()
        return parsed
    except (ValueError,TypeError):
        raise ValidationError({field:'Provide a valid YYYY-MM-DD date from 1900 through 9998.'})


def base_currency(value=BASE_CURRENCY):
    """Confirmed base currency; foreign-currency transactions are a separate policy."""
    if value!=BASE_CURRENCY:
        raise ValidationError({'currency':'The confirmed base currency is INR (Indian rupees).'})
    return BASE_CURRENCY


def financial_year_for(value):
    """Return the confirmed April–March year containing a date, without saving it."""
    value=accounting_date(value,'date')
    year=value.year if value.month>=4 else value.year-1
    if not 1900<=year<=9997:
        raise ValidationError({'date':'The complete financial year must fall within 1900 through 9998.'})
    return date(year,4,1),date(year+1,3,31)


def financial_year(starts_on,ends_on):
    starts_on=accounting_date(starts_on,'starts_on')
    ends_on=accounting_date(ends_on,'ends_on')
    if (starts_on,ends_on)!=financial_year_for(starts_on):
        raise ValidationError({'financial_year':'A financial year must run from 1 April through 31 March of the following year.'})
    return starts_on,ends_on


def money(value,field):
    if isinstance(value,bool) or not isinstance(value,(str,int,Decimal)):
        raise ValidationError({field:'Use an exact decimal amount, with at most two nonzero decimal places.'})
    if isinstance(value,str) and len(value)>80:
        raise ValidationError({field:'Amount is too long.'})
    try:
        amount=Decimal(value)
        if not amount.is_finite() or amount<0 or amount>MAX_AMOUNT:raise ValueError()
        with localcontext() as context:
            context.prec=40
            rounded=amount.quantize(CENT)
        if rounded!=amount:raise ValueError()
    except (InvalidOperation,ValueError,OverflowError):
        raise ValidationError({field:'Enter a nonnegative finite amount with at most two nonzero decimal places and no more than 16 whole digits.'})
    return rounded if rounded else Decimal('0.00')


def balanced_lines(values):
    if not isinstance(values,list) or not 2<=len(values)<=500:
        raise ValidationError({'lines':'Provide between 2 and 500 journal lines.'})
    result=[]
    with localcontext() as context:
        context.prec=40
        debit_total=credit_total=Decimal('0.00')
        for position,value in enumerate(values,1):
            prefix=f'lines.{position}'
            if not isinstance(value,dict) or set(value)-{'account','debit','credit','description'}:
                raise ValidationError({prefix:'Provide account, debit, credit and optional description only.'})
            account=value.get('account')
            if isinstance(account,bool) or not re.fullmatch(r'[1-9][0-9]{0,18}',str(account)) or int(account)>9223372036854775807:
                raise ValidationError({prefix+'.account':'Choose a valid account.'})
            debit=money(value.get('debit','0'),prefix+'.debit')
            credit=money(value.get('credit','0'),prefix+'.credit')
            if (debit>0)==(credit>0):
                raise ValidationError({prefix:'Each line must contain one positive debit or one positive credit, with the other side zero.'})
            description=value.get('description','')
            if not isinstance(description,str) or len(description)>1000:
                raise ValidationError({prefix+'.description':'Use text of at most 1000 characters.'})
            result.append({'position':position,'account':int(account),'debit':debit,'credit':credit,'description':description.strip()})
            debit_total+=debit;credit_total+=credit
        if debit_total!=credit_total:
            raise ValidationError({'lines':f'Debits and credits must balance exactly. Debits {debit_total:.2f}; credits {credit_total:.2f}.'})
    return result,debit_total


def posting_period(posted_on,*,starts_on,ends_on,closed):
    posted_on=accounting_date(posted_on,'posted_on');starts_on=accounting_date(starts_on,'starts_on');ends_on=accounting_date(ends_on,'ends_on')
    if not isinstance(closed,bool) or starts_on>ends_on:
        raise ValidationError({'period':'Configure an ordered period with an explicit open/closed state.'})
    if closed:raise ValidationError({'period':'This period is closed. No journal may be posted into it.'})
    if not starts_on<=posted_on<=ends_on:
        raise ValidationError({'posted_on':'The posting date must fall within the selected open period.'})
    return posted_on
