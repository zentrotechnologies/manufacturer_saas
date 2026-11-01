"""Deterministic journal-review decisions, independent of financial posting."""
from rest_framework.exceptions import ValidationError


def reviewer_selection(members, selected, contributors, allow_contributors):
    if not isinstance(selected,list) or len(selected)>20 or any(type(value) is not int or value<1 for value in selected):
        raise ValidationError({'reviewers':'Select at most 20 manufacturer administrators.'})
    if len(set(selected))!=len(selected):
        raise ValidationError({'reviewers':'A reviewer may be selected only once.'})
    by_id={member.pk:member for member in members}
    if set(selected)-set(by_id):
        raise ValidationError({'reviewers':'Each reviewer must be an active administrator of this manufacturer.'})
    reviewers=[]
    for identifier in sorted(selected):
        member=by_id[identifier]
        if member.user_id in contributors and not allow_contributors:continue
        reviewers.append({'membership_id':member.pk,'user_id':member.user_id,'username':member.user.username})
    if not reviewers:
        raise ValidationError({'reviewers':'No eligible independent reviewer remains. Configure another reviewer or explicitly confirm contributor review in the policy.'})
    return reviewers


def review_decision(mode, reviewers, votes, actor, decision):
    if mode not in ['any','all'] or decision not in ['approve','reject']:
        raise ValidationError('Choose a supported review mode and decision.')
    eligible={row['user_id'] for row in reviewers}
    if actor not in eligible:raise ValidationError('You are not an assigned eligible reviewer.')
    if any(row['actor']==actor for row in votes):raise ValidationError('Your decision is already recorded.')
    updated=[*votes,{'actor':actor,'decision':decision}]
    if any(row['decision']=='reject' for row in updated):return 'rejected',updated
    approved={row['actor'] for row in updated if row['decision']=='approve'}
    return ('approved' if mode=='any' or eligible<=approved else 'pending'),updated
