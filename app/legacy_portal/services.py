class SearchService:
    def echo(self, query):
        from app.legacy_portal.views import SearchRenderer
        return SearchRenderer().render(query)

    def echo_archive(self, query):
        from app.legacy_portal.views import SearchRenderer
        return SearchRenderer().render_archive(query)


class OrderService:
    def retrieve(self, identifier):
        from app.legacy_portal.views import OrderReader
        return OrderReader().read(identifier)

    def filter_orders(self, actor, status):
        from app.legacy_portal.views import OrderFilter, run_order_query
        return run_order_query(OrderFilter(), actor, status)


class CommentService:
    def render(self, comment):
        from app.legacy_portal.templatetags.fmt import CommentFormatter
        return CommentFormatter().render(comment)
