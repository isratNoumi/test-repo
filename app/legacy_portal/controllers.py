from app.legacy_portal.views import OrderFilter, OrderReader, SearchRenderer, run_order_query


def search(request):
    query = request.GET.get("q", "")
    return SearchRenderer().render(query)


def archive_search(request):
    query = request.GET.get("q", "")
    return SearchRenderer().render_archive(query)


def order_detail(request):
    identifier = request.GET["order"]
    return OrderReader().read(identifier)


def filter_orders(request):
    status = request.GET.get("status", "open")
    return run_order_query(OrderFilter(), request.actor, status)
