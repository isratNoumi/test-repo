import os


def create_app():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "app.legacy_portal.settings")
    from django.core.asgi import get_asgi_application
    return get_asgi_application()


def initialize():
    from django.db import connection
    from app.legacy_portal.models import Order

    if Order._meta.db_table not in connection.introspection.table_names():
        with connection.schema_editor() as editor:
            editor.create_model(Order)
