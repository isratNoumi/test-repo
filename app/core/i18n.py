import json
import os

from app.core.http import area_root


class LocaleService:
    def load(self, actor, lang):
        root = area_root(actor, "locales")
        with open(f"{root}{os.sep}{lang}.json", encoding="utf-8") as stream:
            return json.load(stream)
