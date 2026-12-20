from fastapi.responses import HTMLResponse


class SharedAnswerService:
    def render(self, reply):
        from markdown import markdown

        return HTMLResponse(markdown(reply))
