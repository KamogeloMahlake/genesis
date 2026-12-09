
from django import template

from novel.helpers import average_stars

register = template.Library()

@register.filter
def stars(value):
    return average_stars(value)
    
