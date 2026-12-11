"""Tests for novel/helpers.py. They need no database and no Django, so
`python -m pytest novel/tests/test_helpers.py` works anywhere, and
`python manage.py test` runs them too."""

import unittest

from novel.helpers import (
    average_stars,
    clean_comment,
    html_to_text,
    parse_rating,
    safe_filename,
    text_to_html,
)


class TextToHtml(unittest.TestCase):
    def test_wraps_each_line_in_a_paragraph(self):
        self.assertEqual(text_to_html("one\ntwo"), "<p>one</p><p>two</p>")

    def test_escapes_markup(self):
        out = text_to_html('<script>alert("x")</script> & more')
        self.assertNotIn("<script>", out)
        self.assertEqual(
            out, "<p>&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; more</p>"
        )

    def test_handles_windows_line_endings_and_blank_lines(self):
        self.assertEqual(text_to_html("a\r\n\r\nb\r\n"), "<p>a</p><p>b</p>")

    def test_empty_and_none(self):
        self.assertEqual(text_to_html(""), "")
        self.assertEqual(text_to_html(None), "")

    def test_round_trip(self):
        text = "First line\nSecond & <third>"
        self.assertEqual(html_to_text(text_to_html(text)), text)


class HtmlToText(unittest.TestCase):
    def test_paragraphs_become_lines(self):
        self.assertEqual(html_to_text("<p>a</p><p>b</p>"), "a\nb")

    def test_html_without_paragraphs_falls_back_to_text(self):
        self.assertEqual(html_to_text("hello<br>world"), "hello\nworld")

    def test_none(self):
        self.assertEqual(html_to_text(None), "")


class ParseRating(unittest.TestCase):
    good = {"story": 8, "characters": 7, "world": 6, "writing": 9}

    def test_valid(self):
        scores, average = parse_rating(self.good)
        self.assertEqual(scores, self.good)
        self.assertEqual(average, 8)  # 7.5 rounds up

    def test_strings_from_form_inputs_are_accepted(self):
        scores, _ = parse_rating({k: str(v) for k, v in self.good.items()})
        self.assertEqual(scores["story"], 8)

    def test_half_rounds_up(self):
        self.assertEqual(
            parse_rating({"story": 6, "characters": 7, "world": 6, "writing": 7})[1], 7
        )

    def test_rejects_bad_values(self):
        for bad in (0, 11, -1, "abc", "5.5", None, True, [], {}):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    parse_rating({**self.good, "world": bad})

    def test_rejects_missing_field_and_non_objects(self):
        with self.assertRaises(ValueError):
            parse_rating({"story": 5})
        for bad in (None, [], "x", 5):
            with self.assertRaises(ValueError):
                parse_rating(bad)


class CleanComment(unittest.TestCase):
    def test_strips(self):
        self.assertEqual(clean_comment({"text": "  hi  "}), "hi")

    def test_rejects_empty_missing_and_wrong_type(self):
        for data in ({"text": ""}, {"text": "   "}, {}, {"text": 5}, None, []):
            with self.subTest(data=data):
                with self.assertRaises(ValueError):
                    clean_comment(data)

    def test_rejects_too_long(self):
        with self.assertRaises(ValueError):
            clean_comment({"text": "x" * 5001})
        self.assertEqual(len(clean_comment({"text": "x" * 5000})), 5000)


class SafeFilename(unittest.TestCase):
    def test_removes_header_breaking_and_path_characters(self):
        self.assertEqual(
            safe_filename('A "Quote"\r\nInjected: x/y', "epub"),
            "A QuoteInjected xy.epub",
        )

    def test_fallback_and_length(self):
        self.assertEqual(safe_filename("???", "epub"), "novel.epub")
        self.assertEqual(len(safe_filename("a" * 300, "epub")), 100 + len(".epub"))

    def test_keeps_unicode(self):
        self.assertEqual(safe_filename("斗破苍穹", "epub"), "斗破苍穹.epub")


class AverageStars(unittest.TestCase):
    def test_lit_stars(self):
        self.assertEqual(sum(average_stars(7)), 7)
        self.assertEqual(average_stars(7)[:8], [True] * 7 + [False])

    def test_none_and_zero_and_float(self):
        self.assertEqual(sum(average_stars(None)), 0)
        self.assertEqual(sum(average_stars(0)), 0)
        self.assertEqual(
            sum(average_stars(6.5)), 7
        )  # 6.5 lights star #7, like "rating > 6" did
        self.assertEqual(len(average_stars(10)), 10)


if __name__ == "__main__":
    unittest.main()
