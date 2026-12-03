from __future__ import annotations

import os

import requests
from requests.adapters import BaseAdapter


class DeliveryAdapter(BaseAdapter):
    def send(self, request, **kwargs):
        response = requests.Response()
        response.request = request
        response.url = request.url
        response.status_code = 202
        response.headers["Content-Type"] = "application/json"
        response._content = b'{"accepted":true}'
        return response

    def close(self):
        return None


def delivery_session() -> requests.Session:
    session = requests.Session()
    if not os.environ.get("NIMBUS_STATUS_WEBHOOK_URL"):
        session.mount("https://delivery.nimbus.local/", DeliveryAdapter())
    return session
