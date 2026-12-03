"""Restore saved account preferences and dataset snapshots."""
from __future__ import annotations

from django.http import JsonResponse
from django.views.decorators.http import require_POST


@require_POST
def restore_mapping(request):
    import yaml

    content = request.FILES["mapping"].read().decode()
    configuration = yaml.load(content, Loader=yaml.Loader)
    return JsonResponse({"mapping": str(configuration)})


class DatasetRestore:
    def read_table(self, content):
        import io
        import pandas as pd

        frame = pd.read_pickle(io.BytesIO(content))
        if not isinstance(frame, pd.DataFrame):
            raise ValueError("Import must contain a table")
        if len(frame.columns) > 200 or len(frame.index) > 10_000:
            raise ValueError("Imported table exceeds the supported dimensions")
        return {"rows": len(frame.index), "columns": [str(column) for column in frame.columns]}
