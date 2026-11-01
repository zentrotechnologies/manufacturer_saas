from django.urls import path
from .views import configuration,journals,journal_print,reviews,ledger,posting
urlpatterns=[path('accounting/',configuration,name='accounting-configuration'),path('journals/',journals,name='accounting-journals'),path('journal-print/',journal_print,name='accounting-journal-print')]
urlpatterns.append(path('accounting-reviews/',reviews,name='accounting-reviews'))
urlpatterns.append(path('financial-ledger/',ledger,name='accounting-ledger'))
urlpatterns.append(path('manual-posting/',posting,name='accounting-posting'))
