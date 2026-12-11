"""Django tests for the features added with the Midnight library redesign.

Like test_views.py these were written without Django available, so run
``python manage.py test`` once and fix any typo before relying on them.
"""

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from novel.models import Bookmark, Chapter, Genre, Novel, Rating, User


class FeatureBase(TestCase):
    def setUp(self):
        cache.clear()  # the home page caches its context for a minute
        self.reader = User.objects.create_user("reader", password="Str0ng-pass-2")
        self.fantasy = Genre.objects.create(name="Fantasy")
        self.scifi = Genre.objects.create(name="Sci-fi")
        self.a = Novel.objects.create(title="Alpha", status=True)
        self.b = Novel.objects.create(title="Beta", status=False)
        self.c = Novel.objects.create(title="Gamma", status=False)
        self.fantasy.novel.add(self.a, self.b)
        self.scifi.novel.add(self.c)
        self.a1 = Chapter.objects.create(
            novel=self.a, num=1, title="A one", content="<p>x</p>"
        )
        self.a2 = Chapter.objects.create(
            novel=self.a, num=2, title="A two", content="<p>y</p>"
        )
        self.a3 = Chapter.objects.create(
            novel=self.a, num=3, title="A three", content="<p>z</p>"
        )
        self.a4 = Chapter.objects.create(
            novel=self.a, num=4, title="A four", content="<p>w</p>"
        )


class ContinueReadingTests(FeatureBase):
    def test_anonymous_visitors_do_not_see_the_row(self):
        self.assertNotContains(self.client.get(reverse("index")), "Continue reading")

    def test_reader_sees_novel_chapter_and_progress(self):
        Bookmark.objects.create(user=self.reader, novel=self.a, chapter=self.a2)
        self.client.force_login(self.reader)
        response = self.client.get(reverse("index"))
        self.assertContains(response, "Continue reading")
        self.assertContains(response, "A two")
        self.assertContains(response, "50% read")  # chapter 2 of 4

    def test_finished_novel_says_caught_up(self):
        Bookmark.objects.create(user=self.reader, novel=self.a, chapter=self.a4)
        self.client.force_login(self.reader)
        self.assertContains(self.client.get(reverse("index")), "Caught up")

    def test_the_row_is_per_user_and_not_stored_in_the_shared_cache(self):
        Bookmark.objects.create(user=self.reader, novel=self.a, chapter=self.a2)
        self.client.force_login(self.reader)
        self.client.get(reverse("index"))
        self.client.logout()
        self.assertNotContains(self.client.get(reverse("index")), "A two")

    def test_plain_novel_bookmarks_are_not_listed_as_in_progress(self):
        Bookmark.objects.create(user=self.reader, novel=self.a)  # saved, no chapter
        self.client.force_login(self.reader)
        self.assertNotContains(self.client.get(reverse("index")), "Continue reading")


class NovelFilterTests(FeatureBase):
    def titles(self, response):
        return [n.title for n in response.context["novels"]]

    def url(self, order="-id", **query):
        base = reverse("novels", kwargs={"order": order, "page_nr": 1})
        return base + (
            "?" + "&".join(f"{k}={v}" for k, v in query.items()) if query else ""
        )

    def test_genre_filter(self):
        self.assertCountEqual(
            self.titles(self.client.get(self.url(genre=self.scifi.id))), ["Gamma"]
        )

    def test_status_filter(self):
        self.assertCountEqual(
            self.titles(self.client.get(self.url(status="completed"))), ["Alpha"]
        )
        self.assertCountEqual(
            self.titles(self.client.get(self.url(status="ongoing"))), ["Beta", "Gamma"]
        )

    def test_filters_combine(self):
        response = self.client.get(self.url(genre=self.fantasy.id, status="ongoing"))
        self.assertEqual(self.titles(response), ["Beta"])

    def test_nonsense_filter_values_are_ignored_not_errors(self):
        response = self.client.get(self.url(genre="abc", status="evil"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.titles(response)), 3)

    def test_top_rated_puts_unrated_novels_last(self):
        Rating.objects.create(user=self.reader, novel=self.b, average_rating=9)
        Rating.objects.create(user=self.reader, novel=self.a, average_rating=4)
        titles = self.titles(self.client.get(self.url("-avg_rating")))
        self.assertEqual(titles, ["Beta", "Alpha", "Gamma"])

    def test_recently_updated_orders_by_newest_chapter(self):
        Chapter.objects.create(novel=self.c, num=1, title="G one", content="<p>g</p>")
        titles = self.titles(self.client.get(self.url("-updated")))
        self.assertEqual(titles[0], "Gamma")
        self.assertEqual(titles[-1], "Beta")  # no chapters at all

    def test_unknown_ordering_is_still_a_404(self):
        self.assertEqual(self.client.get(self.url("user__password")).status_code, 404)

    def test_filters_survive_into_the_pager_links(self):
        response = self.client.get(self.url(genre=self.fantasy.id))
        self.assertContains(response, f"genre={self.fantasy.id}")


class SimilarNovelTests(FeatureBase):
    def test_novel_page_lists_novels_sharing_a_genre(self):
        response = self.client.get(reverse("novel", args=[self.a.id]))
        self.assertContains(response, "More like this")
        self.assertEqual([n.title for n in response.context["similar"]], ["Beta"])

    def test_no_genres_means_no_section(self):
        lonely = Novel.objects.create(title="Lonely")
        self.assertNotContains(
            self.client.get(reverse("novel", args=[lonely.id])), "More like this"
        )

    def test_share_tags_are_present(self):
        self.assertContains(
            self.client.get(reverse("novel", args=[self.a.id])), 'property="og:title"'
        )


class SanitisedOutputTests(FeatureBase):
    def test_chapter_page_strips_scripts_and_handlers(self):
        evil = Chapter.objects.create(
            novel=self.a,
            num=9,
            title="Evil",
            content='<p>ok</p><script>alert("xss1")</script><img src="/media/x.png" onerror="alert(\'xss2\')">',
        )
        response = self.client.get(reverse("chapter", args=[evil.id]))
        self.assertContains(response, "<p>ok</p>", html=True)
        self.assertNotContains(response, "xss1")
        self.assertNotContains(response, "xss2")
        self.assertNotContains(response, "onerror")

    def test_novel_description_is_sanitised(self):
        self.a.description = '<p>fine</p><a href="javascript:alert(1)">x</a>'
        self.a.save()
        response = self.client.get(reverse("novel", args=[self.a.id]))
        self.assertContains(response, "fine")
        self.assertNotContains(response, "javascript:alert")


class PwaTests(FeatureBase):
    def test_manifest(self):
        response = self.client.get(reverse("manifest"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/manifest+json")
        data = response.json()
        self.assertEqual(data["display"], "standalone")
        self.assertTrue(any(i["purpose"] == "maskable" for i in data["icons"]))

    def test_service_worker_is_served_from_the_root_with_scope_header(self):
        response = self.client.get("/sw.js")
        self.assertEqual(response.status_code, 200)
        self.assertIn("javascript", response["Content-Type"])
        self.assertEqual(response["Service-Worker-Allowed"], "/")
        self.assertContains(response, "/offline")

    def test_offline_page(self):
        self.assertContains(self.client.get(reverse("offline")), "offline")

    def test_every_page_links_the_manifest(self):
        self.assertContains(self.client.get(reverse("index")), 'rel="manifest"')


class ReaderPageTests(FeatureBase):
    def test_dock_links_to_neighbours(self):
        response = self.client.get(reverse("chapter", args=[self.a2.id]))
        self.assertContains(response, f'href="{reverse("chapter", args=[self.a1.id])}"')
        self.assertContains(response, f'href="{reverse("chapter", args=[self.a3.id])}"')
        self.assertContains(response, 'id="reader-dock"')

    def test_first_chapter_has_no_previous_link(self):
        response = self.client.get(reverse("chapter", args=[self.a1.id]))
        self.assertNotContains(response, 'id="prev-chapter"')
        self.assertContains(response, 'id="next-chapter"')
