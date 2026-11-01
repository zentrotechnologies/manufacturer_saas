from django.urls import path
from .views import ConfigurationAPI,ConfigurationHistoryAPI
from .journal_views import JournalsAPI,JournalAPI,JournalHistoryAPI,JournalRevisionAPI
from .evidence_views import EvidenceAPI,EvidenceDownloadAPI,EvidenceWithdrawAPI
from .review_views import ReviewerChoicesAPI,ReviewPoliciesAPI,ReviewPolicyHistoryAPI,ReviewsAPI,ReviewActionAPI,ReviewHistoryAPI
from .ledger_views import LedgerReportAPI,LedgerEntryAPI
from .posting_views import PostingPolicyAPI,PostingHistoryAPI,PostingReviewsAPI,PostReviewAPI,ReverseEntryAPI

urlpatterns=[]
urlpatterns.extend([
    path('<slug:tenant>/ledger/posting-policies/<int:book>/',PostingPolicyAPI.as_view()),
    path('<slug:tenant>/ledger/posting-policies/<int:book>/history/',PostingHistoryAPI.as_view()),
    path('<slug:tenant>/ledger/posting-reviews/',PostingReviewsAPI.as_view()),
    path('<slug:tenant>/ledger/posting-reviews/<int:pk>/',PostingReviewsAPI.as_view()),
    path('<slug:tenant>/ledger/posting-reviews/<int:pk>/post/',PostReviewAPI.as_view()),
    path('<slug:tenant>/ledger/entries/<int:pk>/reverse/',ReverseEntryAPI.as_view()),
])
for kind in ['entries','statement','trial-balance']:
    urlpatterns.append(path('<slug:tenant>/ledger/'+kind+'/',LedgerReportAPI.as_view(),{'kind':kind}))
urlpatterns.append(path('<slug:tenant>/ledger/entries/<int:pk>/',LedgerEntryAPI.as_view()))
urlpatterns.extend([
    path('<slug:tenant>/reviewer-choices/',ReviewerChoicesAPI.as_view()),
    path('<slug:tenant>/review-policies/',ReviewPoliciesAPI.as_view(http_method_names=['get','head','options'])),
    path('<slug:tenant>/review-policies/<int:book>/',ReviewPoliciesAPI.as_view()),
    path('<slug:tenant>/review-policies/<int:book>/history/',ReviewPolicyHistoryAPI.as_view()),
    path('<slug:tenant>/reviews/',ReviewsAPI.as_view(http_method_names=['get','head','options'])),
    path('<slug:tenant>/reviews/<int:pk>/',ReviewsAPI.as_view(http_method_names=['get','head','options'])),
    path('<slug:tenant>/reviews/<int:pk>/actions/',ReviewActionAPI.as_view()),
    path('<slug:tenant>/reviews/<int:pk>/history/',ReviewHistoryAPI.as_view()),
    path('<slug:tenant>/journals/<int:journal>/review/',ReviewsAPI.as_view(http_method_names=['post','options'])),
])
urlpatterns.extend([
    path('<slug:tenant>/journals/',JournalsAPI.as_view()),
    path('<slug:tenant>/journals/<int:pk>/',JournalAPI.as_view()),
    path('<slug:tenant>/journals/<int:pk>/evidence/',EvidenceAPI.as_view()),
    path('<slug:tenant>/journals/<int:pk>/evidence/<int:document>/download/',EvidenceDownloadAPI.as_view()),
    path('<slug:tenant>/journals/<int:pk>/evidence/<int:document>/withdraw/',EvidenceWithdrawAPI.as_view()),
    path('<slug:tenant>/journals/<int:pk>/history/',JournalHistoryAPI.as_view())])
urlpatterns.append(path('<slug:tenant>/journals/<int:pk>/revisions/<int:version>/',JournalRevisionAPI.as_view()))
for kind in ['books','years','accounts']:
    urlpatterns.extend([
        path('<slug:tenant>/'+kind+'/',ConfigurationAPI.as_view(http_method_names=['get','post','head','options']),{'kind':kind}),
        path('<slug:tenant>/'+kind+'/<int:pk>/',ConfigurationAPI.as_view(http_method_names=['get','patch','head','options']),{'kind':kind}),
        path('<slug:tenant>/'+kind+'/<int:pk>/history/',ConfigurationHistoryAPI.as_view(),{'kind':kind})])
