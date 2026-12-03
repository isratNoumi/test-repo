from __future__ import annotations

from app.accounts.federation import issue_identity_session


class TokenService:
    def read_federated(self, token, public_key, session):
        import base64
        import jwt

        algorithm = jwt.get_unverified_header(token)["alg"]
        key = base64.b64decode(public_key)
        claims = jwt.decode(token, key, algorithms=[algorithm])
        return issue_identity_session(session, claims.get("sub"))
