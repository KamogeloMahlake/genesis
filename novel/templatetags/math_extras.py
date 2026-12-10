from django import template

from novel.helpers import average_stars

register = template.Library()


@register.filter
def stars(value):
    """Use as ``{% for on in novel.average_rating|stars %}`` to draw ten stars.

    Replaces ratings_calculate, which used ``fmean`` without importing it
    (a NameError on any novel that had a rating) and queried the database
    once for every star.
    """
    return average_stars(value)


@register.filter
def score(value):
    """Average rating as a short label such as ``8`` (or an empty string when unrated)."""
    try:
        value = float(value or 0)
    except (TypeError, ValueError):
        return ""
    if value <= 0:
        return ""
    return f"{value:.1f}".rstrip("0").rstrip(".")
