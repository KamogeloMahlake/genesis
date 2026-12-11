"""Tests for the standalone helpers added in the second features round.

These use only the standard library plus Pillow, so they also run without Django:
    python -m unittest novel.tests.test_utils
"""

import os
import tempfile
from unittest import TestCase

from novel.ratelimit import client_ip, hit
from novel.thumbnails import make_thumbnail, thumb_name


class FakeCache:
    """Just enough of Django's cache API for the limiter."""

    def __init__(self):
        self.data = {}

    def add(self, key, value, timeout=None):
        if key in self.data:
            return False
        self.data[key] = value
        return True

    def incr(self, key):
        if key not in self.data:
            raise ValueError(key)
        self.data[key] += 1
        return self.data[key]


class RateLimitTests(TestCase):
    def test_allows_up_to_the_limit_then_blocks(self):
        cache = FakeCache()
        results = [hit(cache, "k", 3, 60)[0] for _ in range(5)]
        self.assertEqual(results, [True, True, True, False, False])

    def test_remaining_counts_down_to_zero(self):
        cache = FakeCache()
        self.assertEqual([hit(cache, "k", 3, 60)[1] for _ in range(4)], [2, 1, 0, 0])

    def test_clients_are_counted_separately(self):
        cache = FakeCache()
        for _ in range(3):
            hit(cache, "ip-a", 3, 60)
        self.assertFalse(hit(cache, "ip-a", 3, 60)[0])
        self.assertTrue(hit(cache, "ip-b", 3, 60)[0])

    def test_a_key_that_expires_between_add_and_incr_starts_over(self):
        class Racy(FakeCache):
            def incr(self, key):
                self.data.pop(key, None)  # expired just now
                raise ValueError(key)

        cache = Racy()
        cache.add("k", 5)
        self.assertTrue(hit(cache, "k", 3, 60)[0])

    def test_client_ip_ignores_forwarded_header_unless_trusted(self):
        class Req:
            META = {
                "REMOTE_ADDR": "10.0.0.1",
                "HTTP_X_FORWARDED_FOR": "203.0.113.9, 10.0.0.1",
            }

        self.assertEqual(client_ip(Req), "10.0.0.1")  # a visitor could forge the header
        self.assertEqual(client_ip(Req, trust_proxy=True), "203.0.113.9")

    def test_missing_address_does_not_crash(self):
        class Req:
            META = {}

        self.assertEqual(client_ip(Req), "unknown")


class ThumbnailTests(TestCase):
    def setUp(self):
        from PIL import Image

        self.dir = tempfile.mkdtemp()
        self.big = os.path.join(self.dir, "big.png")
        Image.new("RGB", (1200, 1600), (10, 50, 90)).save(self.big)

    def test_makes_a_smaller_webp_with_the_same_proportions(self):
        from PIL import Image

        dest = os.path.join(self.dir, "t", "192", "x.webp")
        make_thumbnail(self.big, dest, 192)
        with Image.open(dest) as thumb:
            self.assertEqual(thumb.format, "WEBP")
            self.assertEqual(thumb.size, (192, 256))
        self.assertLess(os.path.getsize(dest), os.path.getsize(self.big))

    def test_small_images_are_not_enlarged(self):
        from PIL import Image

        small = os.path.join(self.dir, "small.png")
        Image.new("RGB", (50, 60)).save(small)
        dest = os.path.join(self.dir, "o.webp")
        make_thumbnail(small, dest, 192)
        with Image.open(dest) as thumb:
            self.assertEqual(thumb.size, (50, 60))

    def test_palette_and_transparent_images_convert(self):
        from PIL import Image

        gif = os.path.join(self.dir, "p.gif")
        Image.new("P", (40, 40)).save(gif)
        make_thumbnail(gif, os.path.join(self.dir, "p.webp"), 96)

    def test_no_temp_file_is_left_behind(self):
        dest = os.path.join(self.dir, "a.webp")
        make_thumbnail(self.big, dest, 96)
        self.assertFalse(os.path.exists(dest + ".tmp"))

    def test_a_replaced_cover_gets_a_new_thumbnail_name(self):
        self.assertNotEqual(
            thumb_name("c.png", 100, 192), thumb_name("c.png", 200, 192)
        )
        self.assertEqual(
            thumb_name("c.png", 100.4, 192), thumb_name("c.png", 100.9, 192)
        )


class ReaderSettingsTests(TestCase):
    def test_valid_settings_pass_through(self):
        from novel.helpers import clean_reader_settings

        data = {
            "size": 120,
            "font": "serif",
            "spacing": "1.8",
            "theme": "night",
            "autoNext": True,
        }
        self.assertEqual(clean_reader_settings(data), data)

    def test_bad_values_fall_back_and_unknown_keys_are_dropped(self):
        from novel.helpers import clean_reader_settings

        cleaned = clean_reader_settings(
            {
                "size": "<script>",
                "font": "comic",
                "spacing": "9",
                "theme": "red",
                "autoNext": "yes",
                "evil": 1,
            }
        )
        self.assertEqual(
            cleaned,
            {
                "size": 100,
                "font": "sans",
                "spacing": "1.5",
                "theme": "default",
                "autoNext": False,
            },
        )

    def test_size_is_clamped(self):
        from novel.helpers import clean_reader_settings

        self.assertEqual(clean_reader_settings({"size": 9999})["size"], 200)
        self.assertEqual(clean_reader_settings({"size": -5})["size"], 70)

    def test_non_objects_are_rejected(self):
        from novel.helpers import clean_reader_settings

        for bad in (None, [], "x", 5):
            with self.assertRaises(ValueError):
                clean_reader_settings(bad)
