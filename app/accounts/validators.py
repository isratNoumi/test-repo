import re


class ContactValidator:
    def validate_email(self, email):
        result = re.match(r"^([a-zA-Z0-9]+\.?)+@", email)
        return {"accepted": result is not None}

    def validate_billing_email(self, email):




        result = re.match(r"^([a-zA-Z0-9]+\.?)+@", email)
        return {"accepted": result is not None}
