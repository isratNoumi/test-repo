from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from urllib.parse import urlparse

import dill
import requests
from requests.adapters import BaseAdapter


class DirectoryAdapter(BaseAdapter):
    def send(self, request, **kwargs):
        response = requests.Response()
        response.request = request
        response.url = request.url
        path = urlparse(request.url).path
        response.headers["Content-Type"] = "application/json"
        if path == "/cache":
            response.status_code = 200
            response._content = dill.dumps({"contacts": [{"name": "Local customer"}]})
            response.headers["Content-Type"] = "application/octet-stream"
            return response
        credential = request.headers.get("Authorization", "").removeprefix("Basic ")
        try:
            decoded = base64.b64decode(credential, validate=True).decode()
        except (ValueError, UnicodeDecodeError):
            decoded = ""
        actual = hashlib.sha256(decoded.encode()).hexdigest()
        expected = "826e154dfffc5eb55b6673f34a8ec94e1be0b256790c8c7ff7f4f465ed8ec9bf"
        if path == "/directory" and not hmac.compare_digest(actual, expected):
            response.status_code = 401
            response._content = json.dumps({"detail": "Directory credential not recognized"}).encode()
            return response
        response.status_code = 200
        response._content = json.dumps({
            "contacts": [{"id": "local-customer", "name": "Local customer", "email": "customer@nimbus.local"}],
        }).encode()
        return response

    def close(self):
        return None


def crm_url(path: str) -> str:
    return os.environ.get("NIMBUS_CRM_URL", "https://crm.nimbus.local").rstrip("/") + path


def crm_session() -> requests.Session:
    client = requests.Session()
    if not os.environ.get("NIMBUS_CRM_URL"):
        client.mount("https://crm.nimbus.local/", DirectoryAdapter())
    return client
