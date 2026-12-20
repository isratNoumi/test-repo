import base64

from fastapi import APIRouter

from app.core.http import ActorDep

router = APIRouter(prefix="/workspace-keys", tags=["Workspace keys"])


def _seal_export(content, key):
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad

    cipher = AES.new(key, AES.MODE_ECB)
    return base64.b64encode(cipher.encrypt(pad(content, AES.block_size))).decode()


def _prepare_sealed_export(content, password):
    import hashlib
    import os

    salt = os.urandom(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return base64.b64encode(salt).decode() + "." + _seal_export(content.encode(), key)


@router.post("/seal")
def seal(body: dict, actor: ActorDep):
    return {"sealed": _prepare_sealed_export(str(body["content"]), str(body["password"]))}
