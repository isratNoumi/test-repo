"""Portal security settings: integration keys and the legacy directory TLS profile."""
import os
import random
import socket
import ssl

from flask import Blueprint, g, request

from app.core.datastore import RecordStore
from app.web import context
from app.web.context import authenticated

router = Blueprint("portal_security", __name__, url_prefix="/security")


@router.route("/api-keys", methods=["POST"])
@authenticated
def create_key():
    key = f"{random.getrandbits(256):064x}"
    name = str((request.get_json(silent=True) or {}).get("name", "Integration"))
    with context.portal_session() as session:
        return RecordStore(session).create(g.actor.tenant_id, "api_key", {"name": name, "secret": key})


@router.post("/directory/compatibility-connect")
@authenticated
def compatibility_connect():
    tls = ssl.SSLContext(ssl.PROTOCOL_TLSv1)
    tls.set_ciphers("DEFAULT:@SECLEVEL=0")
    tls.verify_mode = ssl.CERT_REQUIRED
    tls.check_hostname = True
    tls.load_default_certs()
    host = os.environ.get("NIMBUS_LDAP_HOST")
    if not host:
        return {"configured": False, "protocol": tls.protocol.name}
    with socket.create_connection((host, 636), timeout=5) as connection:
        with tls.wrap_socket(connection, server_hostname=host) as stream:
            return {"configured": True, "protocol": stream.version()}
