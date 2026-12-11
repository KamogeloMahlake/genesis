"""On-demand cover thumbnails.

Covers are uploaded at full size (often 1-3 MB) but shown about 100-200 px wide.
``thumbnail_url`` makes a small WebP copy the first time it is asked for, stores it
under MEDIA_ROOT/thumbs/<width>/, and returns its URL. If anything goes wrong it
returns the original URL, so a bad image never breaks a page.
"""

import hashlib
import os

ALLOWED_WIDTHS = (96, 192, 320)


def make_thumbnail(source_path, dest_path, width):
    """Write a WebP no wider than ``width`` to dest_path. Returns True on success."""
    from PIL import Image, ImageOps

    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    with Image.open(source_path) as img:
        img = ImageOps.exif_transpose(img)  # honour phone-camera rotation
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA" if "transparency" in img.info else "RGB")
        if img.width > width:
            img = img.resize((width, max(1, round(img.height * width / img.width))))
        tmp = dest_path + ".tmp"
        img.save(tmp, "WEBP", quality=80, method=4)
    os.replace(tmp, dest_path)  # atomic: no half-written file is ever served
    return True


def thumb_name(name, mtime, width):
    """Stable file name; includes the source's mtime so a replaced cover gets a new thumbnail."""
    digest = hashlib.sha1(f"{name}:{int(mtime)}".encode()).hexdigest()[:16]
    return f"{width}/{digest}.webp"


def thumbnail_url(image_field, width=192):
    """URL of a thumbnail for a Django ImageFieldFile (falls back to the original)."""
    if not image_field:
        return ""
    try:
        from django.conf import settings

        width = min(ALLOWED_WIDTHS, key=lambda w: abs(w - int(width)))
        source = image_field.path
        rel = thumb_name(image_field.name, os.path.getmtime(source), width)
        dest = os.path.join(settings.MEDIA_ROOT, "thumbs", rel)
        if not os.path.exists(dest):
            make_thumbnail(source, dest, width)
        return f"{settings.MEDIA_URL}thumbs/{rel}"
    except Exception:
        # Missing file, remote storage (no .path), unreadable image...: use the original.
        try:
            return image_field.url
        except Exception:
            return ""
