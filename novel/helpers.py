"""Small pure functions used by the views.

They import nothing from Django, so they can be unit-tested without a
database (see novel/tests/test_helpers.py).
"""

import html
import re

from bs4 import BeautifulSoup

RATING_FIELDS = ("story", "characters", "world", "writing")
MAX_COMMENT_LENGTH = 5000


def text_to_html(text):
    """Turn plain text into <p> paragraphs.

    The text is HTML-escaped first. Chapters and descriptions are shown with
    ``|safe``, so without this a chapter containing ``<script>`` would run in
    every reader's browser. Blank lines are dropped.
    """
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "".join(f"<p>{html.escape(line)}</p>" for line in lines if line.strip())


def html_to_text(content):
    """Reverse of text_to_html: HTML back to one paragraph per line."""
    soup = BeautifulSoup(content or "", "html.parser")
    paragraphs = soup.find_all("p")
    if paragraphs:
        return "\n".join(p.get_text() for p in paragraphs)
    return soup.get_text(separator="\n")


def parse_rating(data):
    """Validate a rating payload and return ``(scores, average)``.

    ``scores`` maps story/characters/world/writing to ints from 1 to 10.
    Raises ValueError with a message that is safe to show to the user.
    """
    if not isinstance(data, dict):
        raise ValueError("Invalid form")
    scores = {}
    for name in RATING_FIELDS:
        raw = data.get(name)
        try:
            if isinstance(raw, bool):  # JSON true would otherwise count as 1
                raise TypeError
            value = int(raw)
        except (TypeError, ValueError):
            raise ValueError(f"{name.capitalize()} must be a whole number from 1 to 10")
        if not 1 <= value <= 10:
            raise ValueError(f"{name.capitalize()} must be between 1 and 10")
        scores[name] = value
    average = int(sum(scores.values()) / len(scores) + 0.5)
    return scores, average


def clean_comment(data):
    """Return the stripped comment text from a JSON payload or raise ValueError."""
    if not isinstance(data, dict):
        raise ValueError("Invalid request")
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Comment can not be empty")
    text = text.strip()
    if len(text) > MAX_COMMENT_LENGTH:
        raise ValueError(f"Comments can be at most {MAX_COMMENT_LENGTH} characters")
    return text


def safe_filename(title, extension, fallback="novel"):
    """Make a download file name that cannot break the Content-Disposition header."""
    name = re.sub(r'[\x00-\x1f"\\/:*?<>|]', "", title or "")
    name = re.sub(r"\s+", " ", name).strip(" .")[:100] or fallback
    return f"{name}.{extension}"


def average_stars(value):
    """Ten booleans: which of the ten stars are lit for a 0-10 rating."""
    value = value or 0
    return [i < value for i in range(10)]


READER_THEMES = ("default", "sepia", "light", "night")
READER_SPACINGS = ("1.5", "1.8", "2.1")


def clean_reader_settings(data):
    """Validate reading preferences sent by the browser; unknown keys are dropped.

    The values are written back into style properties by reader.js, so only
    known-safe values may be stored.
    """
    if not isinstance(data, dict):
        raise ValueError("Invalid settings")
    try:
        size = int(data.get("size", 100))
    except (TypeError, ValueError):
        size = 100
    spacing = str(data.get("spacing", "1.5"))
    return {
        "size": min(200, max(70, size)),
        "font": "serif" if data.get("font") == "serif" else "sans",
        "spacing": spacing if spacing in READER_SPACINGS else "1.5",
        "theme": data.get("theme") if data.get("theme") in READER_THEMES else "default",
        "autoNext": data.get("autoNext") is True,
    }
