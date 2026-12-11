"""Allow-list HTML sanitiser (standard library only).

Chapters and novel descriptions are shown to readers as HTML. Some of that
HTML comes from scrapers or authors, so it can contain <script>, onerror=
handlers or javascript: links. clean_html() keeps basic formatting and
drops everything else.

Rules:
  * Only tags in ALLOWED_TAGS survive; other tags are removed but their text stays.
  * Tags in DROP_WITH_CONTENT (script, style, iframe...) are removed together with
    everything inside them.
  * Only the attributes listed in ALLOWED_ATTRS survive (never style or on*).
  * href/src must be http, https, mailto or a relative URL.
  * Unclosed tags are closed, text is always re-escaped.
"""

import re
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlsplit

ALLOWED_TAGS = {
    "p",
    "br",
    "hr",
    "div",
    "span",
    "blockquote",
    "pre",
    "code",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "s",
    "strike",
    "del",
    "ins",
    "mark",
    "small",
    "sub",
    "sup",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "ul",
    "ol",
    "li",
    "dl",
    "dt",
    "dd",
    "a",
    "img",
    "table",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "th",
    "td",
}
VOID_TAGS = {"br", "hr", "img"}
DROP_WITH_CONTENT = {
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "noscript",
    "template",
    "svg",
    "math",
    "form",
    "textarea",
    "select",
    "title",
    "head",
}
ALLOWED_ATTRS = {
    "a": {"href", "title"},
    "img": {"src", "alt", "title"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
}
SAFE_SCHEMES = {"http", "https", "mailto"}
_INVISIBLE = re.compile(r"[\x00-\x20\x7f-\x9f]+")


def _safe_url(value, allow_mailto):
    """Return the URL if it is safe to output, otherwise None."""
    # Browsers ignore tabs/newlines inside a scheme ("java\tscript:"), so remove them before judging.
    url = _INVISIBLE.sub("", value or "")
    if not url:
        return None
    scheme = urlsplit(url).scheme.lower()
    if scheme:
        if scheme not in SAFE_SCHEMES or (scheme == "mailto" and not allow_mailto):
            return None
    elif url.startswith("//"):
        return None  # protocol-relative: let callers use explicit https
    return value.strip()


class _Cleaner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.open = []
        self.skip_tag = None
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if self.skip_tag:
            if tag == self.skip_tag:
                self.skip_depth += 1
            return
        if tag in DROP_WITH_CONTENT:
            self.skip_tag, self.skip_depth = tag, 1
            return
        if tag not in ALLOWED_TAGS:
            return
        parts = [tag]
        allowed = ALLOWED_ATTRS.get(tag, ())
        for name, value in attrs:
            name = (name or "").lower()
            if name not in allowed or value is None:
                continue
            if name in ("href", "src"):
                value = _safe_url(value, allow_mailto=(name == "href"))
                if value is None:
                    continue
            elif name in ("colspan", "rowspan") and not value.isdigit():
                continue
            parts.append(f'{name}="{escape(value, quote=True)}"')
        if tag == "a":
            parts.append('rel="noopener noreferrer nofollow"')
        self.out.append("<" + " ".join(parts) + ">")
        if tag not in VOID_TAGS:
            self.open.append(tag)

    def handle_endtag(self, tag):
        if self.skip_tag:
            if tag == self.skip_tag:
                self.skip_depth -= 1
                if self.skip_depth == 0:
                    self.skip_tag = None
            return
        if tag in VOID_TAGS or tag not in ALLOWED_TAGS or tag not in self.open:
            return
        while self.open:
            closing = self.open.pop()
            self.out.append(f"</{closing}>")
            if closing == tag:
                break

    def handle_data(self, data):
        if not self.skip_tag:
            self.out.append(escape(data, quote=False))

    def finish(self):
        while self.open:
            self.out.append(f"</{self.open.pop()}>")


def clean_html(value):
    """Return a safe version of ``value`` (a str of HTML)."""
    if not value:
        return ""
    cleaner = _Cleaner()
    cleaner.feed(str(value))
    cleaner.close()
    cleaner.finish()
    return "".join(cleaner.out)
