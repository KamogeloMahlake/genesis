"""Django tests for the second features round: drafts and scheduling, follows,
notifications, history, dashboard, saved reader settings, rate limiting, caching.

Written without Django available, so run ``python manage.py test`` once and fix any
typo before relying on them. (Rate limiting is switched off while tests run, so the
limiter tests turn it back on explicitly.)
"""

from datetime import timedelta
from io import StringIO

from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from novel.models import (
    Bookmark,
    Chapter,
    Follow,
    Genre,
    Notification,
    Novel,
    Rating,
    User,
)
from novel.notify import notify_if_due


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.author = User.objects.create_user(
            "author", password="Str0ng-pass-2", email="a@example.com"
        )
        self.fan = User.objects.create_user(
            "fan", password="Str0ng-pass-2", email="fan@example.com"
        )
        self.saver = User.objects.create_user(
            "saver", password="Str0ng-pass-2", email="saver@example.com"
        )
        self.novel = Novel.objects.create(title="Saga", user=self.author)

    def chapter(self, num=1, **kwargs):
        kwargs.setdefault("notified", True)
        return Chapter.objects.create(
            novel=self.novel,
            num=num,
            title=f"Ch {num}",
            content="<p>text</p>",
            **kwargs,
        )


class DraftAndScheduleTests(Base):
    def test_visible_queryset(self):
        live = self.chapter(1)
        draft = self.chapter(2, is_draft=True)
        later = self.chapter(3, publish_at=timezone.now() + timedelta(days=1))
        past = self.chapter(4, publish_at=timezone.now() - timedelta(days=1))
        self.assertCountEqual(Chapter.objects.visible(), [live, past])
        self.assertEqual(draft.status(), "draft")
        self.assertEqual(later.status(), "scheduled")
        self.assertEqual(live.status(), "")

    def test_readers_get_404_for_hidden_chapters(self):
        draft = self.chapter(1, is_draft=True)
        self.assertEqual(
            self.client.get(reverse("chapter", args=[draft.id])).status_code, 404
        )

    def test_author_can_preview_without_counting_a_view(self):
        draft = self.chapter(1, is_draft=True)
        self.client.force_login(self.author)
        response = self.client.get(reverse("chapter", args=[draft.id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Preview")
        draft.refresh_from_db()
        self.assertEqual(draft.views, 0)

    def test_hidden_chapters_are_not_listed_for_readers(self):
        self.chapter(1)
        self.chapter(2, is_draft=True)
        response = self.client.get(reverse("novel", args=[self.novel.id]))
        self.assertEqual([c["title"] for c in response.context["chapters"]], ["Ch 1"])
        self.client.force_login(self.author)
        response = self.client.get(reverse("novel", args=[self.novel.id]))
        self.assertEqual(len(response.context["chapters"]), 2)

    def test_hidden_chapters_do_not_count_or_appear_on_the_home_page(self):
        self.chapter(1)
        self.chapter(2, is_draft=True)
        self.assertEqual(
            self.client.get(reverse("novel", args=[self.novel.id])).context["novel"][
                "num"
            ],
            1,
        )
        titles = [
            c.title
            for c in self.client.get(reverse("index")).context["recent_chapters"]
        ]
        self.assertEqual(titles, ["Ch 1"])

    def test_previous_next_skip_hidden_chapters(self):
        one, two, three = (
            self.chapter(1),
            self.chapter(2, is_draft=True),
            self.chapter(3),
        )
        response = self.client.get(reverse("chapter", args=[one.id]))
        self.assertEqual(response.context["chapter"]["next"], three.id)

    def test_progress_cannot_be_recorded_on_a_hidden_chapter(self):
        draft = self.chapter(1, is_draft=True)
        self.client.force_login(self.fan)
        response = self.client.post(
            reverse("last_read", args=[self.novel.id, draft.id])
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(Bookmark.objects.filter(user=self.fan).exists())

    def test_author_creates_a_draft_through_the_form(self):
        self.client.force_login(self.author)
        response = self.client.post(
            reverse("create_chapter", args=[self.novel.id]),
            {"num": 1, "title": "Secret", "content": "Hello", "is_draft": "on"},
        )
        self.assertEqual(response.status_code, 302)
        chapter = Chapter.objects.get(title="Secret")
        self.assertTrue(chapter.is_draft)
        self.assertFalse(chapter.notified)

    def test_scheduled_time_is_saved(self):
        self.client.force_login(self.author)
        self.client.post(
            reverse("create_chapter", args=[self.novel.id]),
            {
                "num": 1,
                "title": "Soon",
                "content": "Hello",
                "publish_at": "2099-01-01T09:30",
            },
        )
        chapter = Chapter.objects.get(title="Soon")
        self.assertEqual(chapter.publish_at.year, 2099)
        self.assertEqual(chapter.status(), "scheduled")


class NotificationTests(Base):
    def setUp(self):
        super().setUp()
        Follow.objects.create(user=self.fan, author=self.author)
        Bookmark.objects.create(
            user=self.saver, novel=self.novel
        )  # saved, not in progress

    def test_followers_and_savers_are_notified_once(self):
        chapter = self.chapter(1, notified=False)
        self.assertEqual(notify_if_due(chapter), 2)
        self.assertCountEqual(
            Notification.objects.values_list("user__username", flat=True),
            ["fan", "saver"],
        )
        self.assertEqual(notify_if_due(chapter), 0)  # idempotent
        self.assertEqual(Notification.objects.count(), 2)

    def test_the_author_is_never_notified_about_their_own_chapter(self):
        Follow.objects.create(user=self.author, author=self.author)
        notify_if_due(self.chapter(1, notified=False))
        self.assertFalse(Notification.objects.filter(user=self.author).exists())

    def test_nobody_is_told_about_a_draft_until_it_is_published(self):
        draft = self.chapter(1, notified=False, is_draft=True)
        self.assertEqual(notify_if_due(draft), 0)
        self.assertEqual(Notification.objects.count(), 0)
        draft.is_draft = False
        draft.save()
        self.assertEqual(notify_if_due(draft), 2)

    def test_old_chapters_are_not_announced_after_deploying(self):
        self.assertEqual(notify_if_due(self.chapter(1)), 0)  # notified defaults to True

    def test_creating_a_chapter_through_the_form_notifies(self):
        self.client.force_login(self.author)
        self.client.post(
            reverse("create_chapter", args=[self.novel.id]),
            {"num": 1, "title": "New", "content": "x"},
        )
        self.assertEqual(Notification.objects.count(), 2)

    def test_scheduled_command_notifies_when_the_time_comes(self):
        due = self.chapter(
            1, notified=False, publish_at=timezone.now() - timedelta(minutes=1)
        )
        later = self.chapter(
            2, notified=False, publish_at=timezone.now() + timedelta(days=1)
        )
        out = StringIO()
        call_command("publish_scheduled", stdout=out)
        self.assertTrue(Notification.objects.filter(chapter=due).exists())
        self.assertFalse(Notification.objects.filter(chapter=later).exists())

    def test_notifications_page_lists_and_marks_read(self):
        chapter = self.chapter(1, notified=False)
        notify_if_due(chapter)
        self.client.force_login(self.fan)
        response = self.client.get(reverse("notifications"))
        self.assertContains(response, "Ch 1")
        self.assertEqual(len(response.context["new_ids"]), 1)
        self.assertFalse(
            Notification.objects.filter(user=self.fan, read=False).exists()
        )

    def test_bell_shows_unread_count(self):
        notify_if_due(self.chapter(1, notified=False))
        self.client.force_login(self.fan)
        self.assertContains(self.client.get(reverse("index")), "1 unread")

    def test_clear_notifications(self):
        notify_if_due(self.chapter(1, notified=False))
        self.client.force_login(self.fan)
        self.client.post(reverse("clear_notifications"))
        self.assertFalse(Notification.objects.filter(user=self.fan).exists())

    def test_notifications_require_login(self):
        self.assertEqual(self.client.get(reverse("notifications")).status_code, 302)

    def test_digest_emails_unread_once(self):
        notify_if_due(self.chapter(1, notified=False))
        call_command("send_digest", stdout=StringIO())
        self.assertEqual(
            sorted(m.to[0] for m in mail.outbox),
            ["fan@example.com", "saver@example.com"],
        )
        self.assertIn("Saga", mail.outbox[0].body)
        call_command("send_digest", stdout=StringIO())
        self.assertEqual(len(mail.outbox), 2)  # not sent twice


class FollowTests(Base):
    def test_follow_and_unfollow_toggle(self):
        self.client.force_login(self.fan)
        url = reverse("follow", args=["author"])
        self.client.post(url)
        self.assertTrue(
            Follow.objects.filter(user=self.fan, author=self.author).exists()
        )
        self.client.post(url)
        self.assertFalse(Follow.objects.exists())

    def test_cannot_follow_yourself(self):
        self.client.force_login(self.author)
        self.client.post(reverse("follow", args=["author"]))
        self.assertFalse(Follow.objects.exists())

    def test_follow_needs_a_post_and_a_login(self):
        self.assertEqual(
            self.client.get(reverse("follow", args=["author"])).status_code, 405
        )
        self.assertEqual(
            self.client.post(reverse("follow", args=["author"])).status_code, 302
        )

    def test_profile_shows_follow_button_and_count(self):
        Follow.objects.create(user=self.fan, author=self.author)
        self.client.force_login(self.saver)
        response = self.client.get(reverse("profile", args=["author"]))
        self.assertContains(response, "Follow author")
        self.assertContains(response, "1 follower")


class HistoryAndDashboardTests(Base):
    def test_history_lists_in_progress_novels_and_can_be_cleared(self):
        chapter = self.chapter(1)
        Bookmark.objects.create(user=self.fan, novel=self.novel, chapter=chapter)
        self.client.force_login(self.fan)
        self.assertContains(self.client.get(reverse("history")), "Stopped at Ch 1")
        self.client.post(reverse("clear_history"))
        self.assertNotContains(self.client.get(reverse("history")), "Stopped at")

    def test_history_requires_login(self):
        self.assertEqual(self.client.get(reverse("history")).status_code, 302)

    def test_dashboard_numbers(self):
        one, two = self.chapter(1, views=10), self.chapter(2, views=5)
        self.chapter(3, is_draft=True)
        Bookmark.objects.create(user=self.fan, novel=self.novel)
        Bookmark.objects.create(
            user=self.saver, novel=self.novel, chapter=one
        )  # progress, not a save
        Rating.objects.create(user=self.fan, novel=self.novel, average_rating=8)
        Follow.objects.create(user=self.fan, author=self.author)
        self.client.force_login(self.author)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_views"], 15)
        self.assertEqual(response.context["total_saves"], 1)
        self.assertEqual(response.context["followers"], 1)
        self.assertEqual(response.context["drafts"], 1)
        novel = response.context["novels"][0]
        self.assertEqual((novel.chapter_count, novel.saves), (3, 1))
        self.assertEqual(response.context["top_chapters"][0], one)

    def test_dashboard_only_shows_your_own_novels(self):
        Novel.objects.create(title="Someone else", user=self.fan)
        self.client.force_login(self.author)
        titles = [
            n.title for n in self.client.get(reverse("dashboard")).context["novels"]
        ]
        self.assertEqual(titles, ["Saga"])


class ReaderSettingsTests(Base):
    def post(self, data):
        import json

        return self.client.post(
            reverse("reader_settings"),
            json.dumps(data),
            content_type="application/json",
        )

    def test_settings_are_saved_cleaned_and_come_back_on_the_chapter_page(self):
        self.client.force_login(self.fan)
        response = self.post({"size": 130, "font": "serif", "theme": "evil", "junk": 1})
        self.assertEqual(response.status_code, 200)
        self.fan.refresh_from_db()
        self.assertEqual(self.fan.reader_settings["size"], 130)
        self.assertEqual(self.fan.reader_settings["theme"], "default")
        self.assertNotIn("junk", self.fan.reader_settings)
        chapter = self.chapter(1)
        self.assertContains(
            self.client.get(reverse("chapter", args=[chapter.id])),
            'id="reader-defaults"',
        )

    def test_anonymous_users_cannot_save(self):
        self.assertEqual(self.post({"size": 120}).status_code, 401)

    def test_get_is_not_allowed(self):
        self.assertEqual(self.client.get(reverse("reader_settings")).status_code, 405)


class RateLimitTests(Base):
    @override_settings(RATELIMIT_ENABLED=True)
    def test_login_is_limited_per_client(self):
        cache.clear()
        statuses = [
            self.client.post(
                reverse("login"), {"username": "author", "password": "wrong"}
            ).status_code
            for _ in range(12)
        ]
        self.assertNotIn(429, statuses[:10])
        self.assertEqual(statuses[-1], 429)

    @override_settings(RATELIMIT_ENABLED=True)
    def test_the_429_response_says_how_long_to_wait(self):
        cache.clear()
        for _ in range(10):
            self.client.post(reverse("login"), {"username": "x", "password": "y"})
        response = self.client.post(
            reverse("login"), {"username": "x", "password": "y"}
        )
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response["Retry-After"], "60")

    @override_settings(RATELIMIT_ENABLED=False)
    def test_can_be_switched_off(self):
        cache.clear()
        for _ in range(15):
            response = self.client.post(
                reverse("login"), {"username": "x", "password": "y"}
            )
        self.assertNotEqual(response.status_code, 429)

    @override_settings(RATELIMIT_ENABLED=True)
    def test_normal_page_views_are_not_limited(self):
        cache.clear()
        for _ in range(30):
            self.assertEqual(self.client.get(reverse("index")).status_code, 200)


class CachingTests(Base):
    def test_genre_chips_are_cached(self):
        genre = Genre.objects.create(name="Fantasy")
        genre.novel.add(self.novel)
        url = reverse("novels", kwargs={"order": "-id", "page_nr": 1})
        self.assertContains(self.client.get(url), "Fantasy")
        Genre.objects.create(name="Brand new").novel.add(self.novel)
        self.assertNotContains(
            self.client.get(url), "Brand new"
        )  # still the cached list
        cache.clear()
        self.assertContains(self.client.get(url), "Brand new")

    def test_browse_pages_are_cached_briefly_for_everyone(self):
        url = reverse("novels", kwargs={"order": "-id", "page_nr": 1})
        self.client.get(url)
        Novel.objects.create(title="Just added")
        self.assertNotContains(self.client.get(url), "Just added")

    def test_similar_novels_are_cached_per_novel(self):
        genre = Genre.objects.create(name="Fantasy")
        other = Novel.objects.create(title="Twin")
        genre.novel.add(self.novel, other)
        self.client.get(reverse("novel", args=[self.novel.id]))
        self.assertIsNotNone(cache.get(f"similar:{self.novel.pk}"))

    def test_manifest_and_offline_page_send_cache_headers(self):
        self.assertIn(
            "max-age=86400", self.client.get(reverse("manifest"))["Cache-Control"]
        )
        self.assertIn(
            "max-age=86400", self.client.get(reverse("offline"))["Cache-Control"]
        )

    def test_service_worker_is_never_cached_and_knows_the_media_prefix(self):
        response = self.client.get("/sw.js")
        self.assertEqual(response["Cache-Control"], "no-cache")
        self.assertContains(response, "genesis-images-")


class ThemeAndLayoutTests(Base):
    def test_theme_toggle_and_early_theme_script_are_on_every_page(self):
        response = self.client.get(reverse("index"))
        self.assertContains(response, 'id="theme-toggle"')
        self.assertContains(response, "genesis.theme")

    def test_logged_in_menu_has_the_new_pages(self):
        self.client.force_login(self.fan)
        response = self.client.get(reverse("index"))
        for name in ("history", "notifications", "dashboard"):
            self.assertContains(response, reverse(name))
