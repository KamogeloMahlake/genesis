from django import template
from django.utils.safestring import mark_safe

from novel.sanitize import clean_html

register = template.Library()


@register.filter(name="clean_html")
def clean_html_filter(value):
    """Use instead of ``|safe`` for chapter text and novel descriptions."""
    return mark_safe(clean_html(value))
