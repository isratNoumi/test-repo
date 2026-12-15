"""Django views for the invoice archive: scanned copies, archive branches and the mirror host."""
from __future__ import annotations

from django import forms

class ScanResizeForm(forms.Form):
    size = forms.CharField(max_length=40, required=False)


