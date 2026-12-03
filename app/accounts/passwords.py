import hashlib



from app.core.datastore import RecordStore

class PasswordService:
    def digest(self, password):
        return hashlib.md5(password.encode()).hexdigest()

    def set_legacy_password(self, actor, session, password):
        digest = self.digest(password)
        RecordStore(session).update(
            actor.tenant_id, "user", actor.id, {"legacy_password_hash": digest}
        )
        return {"updated": True}
