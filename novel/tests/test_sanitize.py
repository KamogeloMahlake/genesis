from unittest import TestCase

from novel.sanitize import clean_html


class CleanHtmlTests(TestCase):
    def test_keeps_basic_formatting(self):
        html = "<p>Hello <strong>bold</strong> and <em>soft</em><br>line</p>"
        self.assertEqual(clean_html(html), html)

    def test_script_is_removed_with_its_content(self):
        self.assertEqual(
            clean_html("<p>a</p><script>alert(1)</script><p>b</p>"), "<p>a</p><p>b</p>"
        )

    def test_unclosed_script_swallows_the_rest(self):
        self.assertNotIn("alert", clean_html("<p>a</p><script>alert(1)"))

    def test_event_handlers_and_style_are_stripped(self):
        out = clean_html(
            '<img src="/media/x.png" onerror="alert(1)" style="x"><p onclick="y()">t</p>'
        )
        self.assertEqual(out, '<img src="/media/x.png"><p>t</p>')

    def test_javascript_links_are_dropped(self):
        for href in (
            "javascript:alert(1)",
            "JaVaScRiPt:alert(1)",
            "java\tscript:alert(1)",
            "&#106;avascript:alert(1)",
            "data:text/html,x",
            "//evil.test/x",
        ):
            out = clean_html(f'<a href="{href}">x</a>')
            self.assertNotIn("href", out, href)
            self.assertIn(">x</a>", out)

    def test_http_and_relative_links_are_kept_with_rel(self):
        out = clean_html(
            '<a href="https://example.com/a?b=1&amp;c=2">x</a><a href="/novel/3">y</a>'
        )
        self.assertIn('href="https://example.com/a?b=1&amp;c=2"', out)
        self.assertIn('href="/novel/3"', out)
        self.assertIn('rel="noopener noreferrer nofollow"', out)

    def test_unknown_tags_are_unwrapped_but_text_stays(self):
        self.assertEqual(clean_html("<font color=red>hi</font>"), "hi")

    def test_stray_angle_brackets_are_escaped(self):
        self.assertEqual(clean_html("1 < 2 & 3 > 2"), "1 &lt; 2 &amp; 3 &gt; 2")

    def test_unclosed_tags_are_closed(self):
        self.assertEqual(clean_html("<p><em>open"), "<p><em>open</em></p>")

    def test_stray_end_tags_are_ignored(self):
        self.assertEqual(clean_html("a</div></p>b"), "ab")

    def test_comments_and_iframes_are_dropped(self):
        self.assertEqual(clean_html("a<!-- c --><iframe src=x>inner</iframe>b"), "ab")

    def test_empty_values(self):
        self.assertEqual(clean_html(None), "")
        self.assertEqual(clean_html(""), "")

    def test_image_with_remote_http_source_is_allowed_but_data_uri_is_not(self):
        self.assertIn(
            'src="https://a.test/x.png"', clean_html('<img src="https://a.test/x.png">')
        )
        self.assertNotIn(
            "src", clean_html('<img src="data:image/svg+xml;base64,AAAA">')
        )
