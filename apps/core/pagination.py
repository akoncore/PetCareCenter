from rest_framework import serializers
from rest_framework.pagination import PageNumberPagination


class ApiPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100

    def paginate_queryset(self, queryset, request, view=None):
        class Query(serializers.Serializer):
            page = serializers.IntegerField(min_value=1, required=False)
            page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)
        query = Query(data=request.query_params)
        query.is_valid(raise_exception=True)
        if not queryset.ordered:
            queryset = queryset.order_by('pk')
        return super().paginate_queryset(queryset, request, view)
