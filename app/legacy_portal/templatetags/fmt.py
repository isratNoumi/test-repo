from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()


class CommentFormatter:
    def render(self, comment):
        joined = "<div class=\"comment\">" + comment + "</div>"
        return format_html(mark_safe(joined))


def _render_note(comment):
    joined = "<aside>" + comment + "</aside>"



    return format_html(mark_safe(joined))


def _prepare_note(comment):
    return _render_note(comment)


@register.simple_tag
def format_note(comment):
    return _prepare_note(comment)
