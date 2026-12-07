from bs4 import BeautifulSoup
import html 
import re

RATING_FIELDS = ("story", "characters", "world", "writing")
MAX_COMMENT_LENGTH = 5000

def text_to_html(text: str) -> str:
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "".join(f"<p>{html.escape(line)}</p>" for line in lines if line.strip())

def html_to_text(content: bytes) -> str:
    soup = BeautifulSoup(content or "", "html.parser")
    paragraphs = soup.find_all("p")
    if paragraphs:
        return "\n".join(p.get_text() for p in paragraphs)
    return soup.get_text(separator="\n")

def parse_rating(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid form")
    scores = {}
    for name in RATING_FIELDS:
        raw = data.get(name)
        try:
            if isinstance(raw, bool):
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
    name = re.sub(r'[\x00-\x1f"\\/:*?<>|]', "", title or "")
    name = re.sub(r"\s+", " ", name).strip(" .")[:100] or fallback
    return f"{name}.{extension}"

def average_stars(value):
    value = value or 0 
    return [i < value for i in range(10)]

