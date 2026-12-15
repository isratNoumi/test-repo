"""Restore saved dashboard and toolbar state."""
from __future__ import annotations

import base64
import pickle

class LayoutRestorer:
    def restore_toolbar(self, stored):
        state = pickle.loads(base64.b64decode(stored))
        return {"toolbar": str(state)}
