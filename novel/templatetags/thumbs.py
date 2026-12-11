from django import template

from novel.thumbnails import thumbnail_url

register = template.Library()


@register.filter
def thumb(image_field, width=192):
    """{{ novel.novel_image|thumb:192 }} gives a small WebP URL (or the original on error)."""
    return thumbnail_url(image_field, width)
