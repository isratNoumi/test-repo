class MessageService:
    def preview(self, pattern, context):
        from jinja2 import Environment

        template = Environment().from_string(pattern)
        return {"message": template.render(**context)}
