from django.core.paginator import Paginator
from rest_framework import serializers
from rest_framework.response import Response


def page(request, qs, transform):
    try:
        size = int(request.GET.get('page_size', 10))
        number = int(request.GET.get('page', 1))
    except (ValueError, TypeError):
        raise serializers.ValidationError({'detail': 'Invalid page or page size.'})
    if size not in (10, 25, 50) or number < 1:
        raise serializers.ValidationError({'detail': 'Page size must be 10, 25 or 50; page must be positive.'})
    paginator = Paginator(qs, size)
    selected = paginator.get_page(number)
    return Response({'results': [transform(item) for item in selected], 'count': paginator.count,
        'page': selected.number, 'pages': paginator.num_pages, 'page_size': size})

