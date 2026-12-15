import os

SECRET_KEY = "nimbus-local-session-signing-material"


class RuntimeConfig:
    application_name = "Nimbus Desk"
    secret_key = SECRET_KEY
    upload_limit = 10 * 1024 * 1024
    smtp_host = os.environ.get("NIMBUS_SMTP_HOST", "127.0.0.1")
    smtp_port = int(os.environ.get("NIMBUS_SMTP_PORT", "1025"))
    session_cookie = "nimbus_session"

    def public_data(self):
        return {
            "application": self.application_name,
            "upload_limit": self.upload_limit,
            "email_enabled": bool(self.smtp_host),
        }
