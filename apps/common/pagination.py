from rest_framework.pagination import PageNumberPagination


class StandardResultsSetPagination(PageNumberPagination):
    """Standard ERP list paging. Filters and branch isolation run before pagination.

    Use ?page=2&page_size=50 (or 12, 20, 100). Existing internal lookups
    can still request up to 500 rows without breaking their consumers.
    """

    page_size = 12
    page_query_param = "page"
    page_size_query_param = "page_size"
    max_page_size = 500
