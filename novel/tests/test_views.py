"""Django tests for the views. Run with:  python manage.py test

NOTE: these were written without being able to run Django in the environment
where the project was improved, so run them once on your machine and fix any
typo before trusting them. Each test is named after the bug it guards against.
"""

import json

from django.test import Client, TestCase
from django.urls import reverse

from novel.models import Bookmark, Chapter, Comment, Genre, Novel, Rating, User


def post_json(client, url, payload, method="post"):
    return getattr(client, method)(
        url, data=json.dumps(payload), content_type="application/json"
    )


class BaseCase(TestCase):
    def setUp(self):
        self.author = User.objects.create_user("author", password="Str0ng-pass-1")
        self.reader = User.objects.create_user("reader", password="Str0ng-pass-2")
        self.novel = Novel.objects.create(
            title="Test Novel", user=self.author, description="<p>d</p>"
        )
        self.chapter = Chapter.objects.create(
            novel=self.novel, num=1, title="One", content="<p>text</p>"
        )


class BookmarkTests(BaseCase):
    def test_removing_a_bookmark_keeps_the_novel(self):
        self.client.force_login(self.reader)
        url = reverse("bookmark", args=[self.novel.id])
        self.assertEqual(self.client.post(url).json()["message"], "Added")
        self.assertEqual(self.client.post(url).json()["message"], "Removed")
        self.assertTrue(Novel.objects.filter(pk=self.novel.pk).exists())
        self.assertTrue(Chapter.objects.filter(pk=self.chapter.pk).exists())
        self.assertFalse(Bookmark.objects.filter(user=self.reader).exists())

    def test_bookmark_needs_post_and_login(self):
        url = reverse("bookmark", args=[self.novel.id])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url).status_code, 401)


class CsrfTests(BaseCase):
    def test_write_endpoints_reject_posts_without_a_token(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.reader)
        self.assertEqual(
            post_json(
                strict,
                reverse("compose", args=["novel"]),
                {"text": "x", "id": self.novel.id},
            ).status_code,
            403,
        )
        self.assertEqual(
            post_json(strict, reverse("rating", args=[self.novel.id]), {}).status_code,
            403,
        )
        self.assertEqual(
            strict.post(reverse("bookmark", args=[self.novel.id])).status_code, 403
        )


class RatingTests(BaseCase):
    def test_valid_rating_is_saved_and_summarised(self):
        self.client.force_login(self.reader)
        url = reverse("rating", args=[self.novel.id])
        body = post_json(
            self.client, url, {"story": 8, "characters": 7, "world": 6, "writing": 9}
        ).json()
        self.assertEqual(body["count"], 1)
        self.assertEqual(body["story"], 8)
        self.assertTrue(body["madeRating"])
        self.assertEqual(Rating.objects.get().average_rating, 8)

    def test_invalid_rating_is_a_400_not_a_500(self):
        self.client.force_login(self.reader)
        url = reverse("rating", args=[self.novel.id])
        for payload in (
            {"story": "abc", "characters": 5, "world": 5, "writing": 5},
            {"story": 99, "characters": 5, "world": 5, "writing": 5},
            {},
        ):
            self.assertEqual(post_json(self.client, url, payload).status_code, 400)
        self.assertEqual(Rating.objects.count(), 0)

    def test_second_rating_is_refused(self):
        self.client.force_login(self.reader)
        url = reverse("rating", args=[self.novel.id])
        good = {"story": 5, "characters": 5, "world": 5, "writing": 5}
        post_json(self.client, url, good)
        self.assertEqual(post_json(self.client, url, good).status_code, 403)

    def test_guest_cannot_rate(self):
        url = reverse("rating", args=[self.novel.id])
        self.assertEqual(post_json(self.client, url, {}).status_code, 401)

    def test_home_page_renders_with_rated_novels(self):
        # Used to crash: the template filter called fmean without importing it.
        Rating.objects.create(
            user=self.reader,
            novel=self.novel,
            story=7,
            writing=7,
            world=7,
            characters=7,
            average_rating=7,
        )
        response = self.client.get(reverse("index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "fa fa-star checked")


class ChapterTests(BaseCase):
    def test_reading_counts_views_for_chapter_and_novel(self):
        self.client.get(reverse("chapter", args=[self.chapter.id]))
        self.client.get(reverse("chapter", args=[self.chapter.id]))
        self.chapter.refresh_from_db()
        self.novel.refresh_from_db()
        self.assertEqual((self.chapter.views, self.novel.views), (2, 2))

    def test_next_link_works_when_numbers_have_gaps(self):
        later = Chapter.objects.create(
            novel=self.novel, num=5, title="Five", content="x"
        )
        view = self.chapter.view()
        self.assertEqual(view["next"], later.id)
        self.assertIsNone(view["previous"])
        self.assertEqual(later.view()["previous"], self.chapter.id)

    def test_chapter_text_is_escaped_when_an_author_saves_it(self):
        self.client.force_login(self.author)
        response = self.client.post(
            reverse("create_chapter", args=[self.novel.id]),
            {"num": 2, "title": "Two", "content": "<script>alert(1)</script>"},
        )
        self.assertEqual(response.status_code, 302)
        saved = Chapter.objects.get(num=2)
        self.assertNotIn("<script>", saved.content)

    def test_duplicate_chapter_number_is_a_form_error(self):
        self.client.force_login(self.author)
        response = self.client.post(
            reverse("create_chapter", args=[self.novel.id]),
            {"num": 1, "title": "Dup", "content": "x"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Chapter.objects.filter(novel=self.novel).count(), 1)

    def test_only_the_author_can_add_chapters(self):
        self.client.force_login(self.reader)
        response = self.client.post(
            reverse("create_chapter", args=[self.novel.id]),
            {"num": 2, "title": "Two", "content": "x"},
        )
        self.assertEqual(response.status_code, 403)


class DeleteTests(BaseCase):
    def test_delete_requires_post(self):
        self.client.force_login(self.author)
        self.assertEqual(
            self.client.get(
                reverse("delete", args=["novel", self.novel.id])
            ).status_code,
            405,
        )
        self.assertTrue(Novel.objects.filter(pk=self.novel.pk).exists())

    def test_only_the_owner_can_delete(self):
        self.client.force_login(self.reader)
        self.assertEqual(
            self.client.post(
                reverse("delete", args=["novel", self.novel.id])
            ).status_code,
            403,
        )
        self.assertTrue(Novel.objects.filter(pk=self.novel.pk).exists())

    def test_owner_can_delete_chapter_then_novel(self):
        self.client.force_login(self.author)
        self.client.post(reverse("delete", args=["chapter", self.chapter.id]))
        self.assertFalse(Chapter.objects.filter(pk=self.chapter.pk).exists())
        self.client.post(reverse("delete", args=["novel", self.novel.id]))
        self.assertFalse(Novel.objects.filter(pk=self.novel.pk).exists())

    def test_unknown_kind_is_404(self):
        self.client.force_login(self.author)
        self.assertEqual(
            self.client.post(reverse("delete", args=["user", 1])).status_code, 404
        )


class CommentTests(BaseCase):
    def test_compose_reply_like_edit_delete(self):
        self.client.force_login(self.reader)
        self.assertEqual(
            post_json(
                self.client,
                reverse("compose", args=["novel"]),
                {"text": "Nice", "id": self.novel.id},
            ).status_code,
            201,
        )
        comment = Comment.objects.get()
        self.assertEqual(
            post_json(
                self.client, reverse("reply", args=[comment.id]), {"text": "Thanks"}
            ).status_code,
            201,
        )

        self.client.post(reverse("like", args=[comment.id]))
        self.assertEqual(comment.like.count(), 1)
        self.client.post(
            reverse("dislike", args=[comment.id])
        )  # switching removes the like
        self.assertEqual((comment.like.count(), comment.dislike.count()), (0, 1))

        edited = post_json(
            self.client,
            reverse("editcomments", args=[comment.id]),
            {"text": "Edited"},
            method="put",
        )
        self.assertEqual(edited.status_code, 200)
        comment.refresh_from_db()
        self.assertEqual(
            comment.comment, "Edited"
        )  # used to write to a non-existent field

        self.client.post(reverse("delete_comment", args=[comment.id]))
        self.assertFalse(Comment.objects.filter(pk=comment.pk).exists())

    def test_empty_and_malformed_comments_are_400(self):
        self.client.force_login(self.reader)
        url = reverse("compose", args=["novel"])
        self.assertEqual(
            post_json(
                self.client, url, {"text": "  ", "id": self.novel.id}
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                url, data="not json", content_type="application/json"
            ).status_code,
            400,
        )

    def test_only_the_author_can_edit_or_delete(self):
        comment = Comment.objects.create(
            user=self.author, novel=self.novel, comment="mine"
        )
        self.client.force_login(self.reader)
        self.assertEqual(
            post_json(
                self.client,
                reverse("editcomments", args=[comment.id]),
                {"text": "x"},
                method="put",
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse("delete_comment", args=[comment.id])).status_code,
            403,
        )

    def test_comment_pages_handle_bad_input(self):
        self.assertEqual(
            self.client.get(reverse("comments", args=["novel", 9999, 1])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("comments", args=["novel", self.novel.id, 9])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("comments", args=["other", self.novel.id, 1])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("comments", args=["novel", self.novel.id, 1])
            ).status_code,
            200,
        )


class ListingTests(BaseCase):
    def test_unknown_ordering_is_404_not_a_column_probe(self):
        self.assertEqual(self.client.get("/novels/user__password/1").status_code, 404)
        self.assertEqual(self.client.get("/novels/nonsense/1").status_code, 404)
        self.assertEqual(self.client.get("/novels/-views/1").status_code, 200)

    def test_search(self):
        self.assertEqual(
            self.client.get("/search/0").json(), []
        )  # no q: used to be a 500
        self.assertEqual(
            self.client.get("/search/0?q=test").json(),
            [{"id": self.novel.id, "title": "Test Novel"}],
        )
        self.assertEqual(self.client.get("/search/1?q=test").status_code, 200)

    def test_epub_download_has_a_safe_header(self):
        self.novel.title = 'Bad "name"\r\nX: y'
        self.novel.save()
        response = self.client.get(reverse("epub", args=[self.novel.id]))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("\n", response["Content-Disposition"])


class AccountTests(BaseCase):
    def test_register_enforces_password_rules(self):
        response = self.client.post(
            reverse("register"),
            {"username": "new", "email": "", "password": "123", "confirmation": "123"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="new").exists())
        ok = self.client.post(
            reverse("register"),
            {
                "username": "new",
                "email": "",
                "password": "Str0ng-pass-3",
                "confirmation": "Str0ng-pass-3",
            },
        )
        self.assertEqual(ok.status_code, 302)

    def test_login_redirects_to_next_but_not_to_other_sites(self):
        data = {"username": "reader", "password": "Str0ng-pass-2"}
        self.assertEqual(
            self.client.post(reverse("login"), {**data, "next": "/bookmarks"})[
                "Location"
            ],
            "/bookmarks",
        )
        self.client.logout()
        self.assertEqual(
            self.client.post(
                reverse("login"), {**data, "next": "https://evil.example/"}
            )["Location"],
            reverse("index"),
        )

    def test_login_required_pages_send_guests_to_the_login_page(self):
        response = self.client.get(reverse("bookmarks"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("/login"))


class NovelFormTests(BaseCase):
    def test_duplicate_title_is_a_form_error_and_new_genres_appear(self):
        genre = Genre.objects.create(
            name="Fantasy"
        )  # created after import: used to be missing
        self.client.force_login(self.author)
        response = self.client.post(
            reverse("create_novel"),
            {"title": "test novel", "description": "x", "genres": [genre.id]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Novel.objects.count(), 1)
        ok = self.client.post(
            reverse("create_novel"),
            {"title": "Another", "description": "x", "genres": [genre.id]},
        )
        self.assertEqual(ok.status_code, 302)
        self.assertEqual(Novel.objects.get(title="Another").genres.count(), 1)
