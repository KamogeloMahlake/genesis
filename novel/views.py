import json
import logging
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import EmptyPage, Paginator
from django.db import transaction
from django.db.models import Avg, Count, F, OuterRef, Q, Subquery, Sum
from django.http import Http404, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils.html import escape
from django.utils.http import (
    content_disposition_header,
    url_has_allowed_host_and_scheme,
)
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_POST

from novel.forms import EditProfileForm, NewChapterForm, NewNovelForm
from novel.helpers import (
    clean_comment,
    clean_reader_settings,
    html_to_text,
    parse_rating,
    safe_filename,
    text_to_html,
)
from novel.models import (
    Bookmark,
    Chapter,
    Comment,
    Follow,
    Genre,
    Notification,
    Novel,
    Rating,
    User,
)
from novel.notify import notify_if_due
from novel.ratelimit import rate_limited

NOVEL_ORDERINGS = {
    "title",
    "-title",
    "id",
    "-id",
    "views",
    "-views",
    "date",
    "-date",
    "-avg_rating",
    "-updated",
}

logger = logging.getLogger("genesis.moderation")

def _json_body(request):
    """The request's JSON object, or None if it is missing or not an object."""
    try:
        data = json.loads(request.body or b"null")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _login_required_json():
    return JsonResponse({"error": "You must log in first"}, status=401)


# ------------------------------------------------------------------ ratings
def _rating_summary(novel, user):
    totals = novel.novel_ratings.aggregate(
        story=Avg("story"),
        characters=Avg("characters"),
        world=Avg("world"),
        writing=Avg("writing"),
        average=Avg("average_rating"),
        count=Count("id"),
    )
    count = totals.pop("count")
    summary = {key: round(value, 1) if value else 0 for key, value in totals.items()}
    summary["count"] = count
    summary["madeRating"] = (not user.is_authenticated) or novel.novel_ratings.filter(
        user=user
    ).exists()
    return summary


@rate_limited("rating", 20, 60, json=True)
def rating(request, id):
    novel = get_object_or_404(Novel, pk=id)

    if request.method == "POST":
        if not request.user.is_authenticated:
            return _login_required_json()
        if novel.novel_ratings.filter(user=request.user).exists():
            return JsonResponse({"error": "Already made a rating"}, status=403)
        try:
            scores, average = parse_rating(_json_body(request))
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)

        Rating.objects.create(
            novel=novel, user=request.user, average_rating=average, **scores
        )

    return JsonResponse(_rating_summary(novel, request.user))


# -------------------------------------------------------------------- users
def profile(request, username):
    user = get_object_or_404(User, username=username)
    novels = Novel.objects.filter(user=user).order_by("-id")
    return render(
        request,
        "novel/profile.html",
        {
            "profile_user": user.serialize(request.user),
            "novels": [novel.serialize(request.user) for novel in novels],
            "is_own_profile": request.user == user,
            "is_following": request.user.is_authenticated
            and Follow.objects.filter(user=request.user, author=user).exists(),
            "followers_count": user.followers.count(),
        },
    )


@login_required
def edit_profile(request):
    user = get_object_or_404(User, pk=request.user.pk)

    if request.method == "POST":
        form = EditProfileForm(request.POST, request.FILES, instance=user)
        if form.is_valid():
            form.save()
            return HttpResponseRedirect(
                reverse("profile", kwargs={"username": user.username})
            )
        return render(
            request,
            "novel/edit_profile.html",
            {"form": form, "errors": form.errors},
        )

    return render(
        request, "novel/edit_profile.html", {"form": EditProfileForm(instance=user)}
    )


@login_required
def bookmarks(request):
    saved = Bookmark.objects.filter(user=request.user, chapter=None).select_related(
        "novel"
    )
    return render(
        request,
        "novel/bookmarks.html",
        {"novels": [b.novel.serialize(request.user) for b in saved if b.novel]},
    )


@require_POST
def bookmark(request, id):
    """Toggle a novel in the reader's bookmarks."""
    if not request.user.is_authenticated:
        return _login_required_json()
    novel = get_object_or_404(Novel, pk=id)
    existing = Bookmark.objects.filter(user=request.user, novel=novel, chapter=None)
    if existing.exists():
        existing.delete()
        return JsonResponse({"message": "Removed"})
    Bookmark.objects.create(user=request.user, novel=novel)
    return JsonResponse({"message": "Added"})


@require_POST
def last_read(request, novel_id, chapter_id):
    """Remember the chapter a reader reached, one per novel."""
    if not request.user.is_authenticated:
        return JsonResponse({"message": "Failure"})
    chapter = get_object_or_404(
        Chapter.objects.visible(), pk=chapter_id, novel_id=novel_id
    )
    with transaction.atomic():
        Bookmark.objects.filter(
            user=request.user, novel_id=novel_id, chapter__isnull=False
        ).delete()
        Bookmark.objects.create(user=request.user, novel_id=novel_id, chapter=chapter)
    return JsonResponse({"message": "Success"})


LIST_CACHE_SECONDS = 60
SLOW_CACHE_SECONDS = 300


def _genre_chips():
    """Genres that have novels, as plain dicts (cached: it changes rarely, every browse page shows it)."""
    chips = cache.get("genre-chips")
    if chips is None:
        chips = list(
            Genre.objects.filter(novel__isnull=False)
            .distinct()
            .order_by("name")
            .values("id", "name")
        )
        cache.set("genre-chips", chips, SLOW_CACHE_SECONDS)
    return chips


def _similar_novels(novel):
    """Up to six novels sharing the most genres with ``novel`` (cached per novel)."""
    key = f"similar:{novel.pk}"
    similar = cache.get(key)
    if similar is None:
        genre_ids = list(novel.genres.values_list("id", flat=True))
        similar = []
        if genre_ids:
            similar = list(
                Novel.objects.filter(genres__id__in=genre_ids)
                .exclude(pk=novel.pk)
                .annotate(
                    shared=Count("genres", distinct=True),
                    avg_rating=Avg("novel_ratings__average_rating"),
                )
                .order_by("-shared", "-views")[:6]
            )
        cache.set(key, similar, SLOW_CACHE_SECONDS)
    return similar


def _can_manage(novel, user):
    if not user.is_authenticated:
        return False
    return user.is_superuser or (bool(novel.user_id) and novel.user_id == user.id)


def _audit(request, obj, owner_id, flag, message):
    """Leave a trace when a superuser changes someone else's content."""
    user = request.user
    if not user.is_superuser or owner_id == user.id:
        return
    logger.info("superuser %s: %s %s #%s", user.username, message, type(obj).__name__, obj.pk)
    LogEntry.objects.log_actions(
            user.pk, type(obj).objects.filter(pk=obj.pk), flag, message, single_object=True
            )


def _chapters_for(novel, user):
    """Readers see published chapters; the author also sees drafts and scheduled ones."""
    chapters = novel.chapters.all()
    return chapters if _can_manage(novel, user) else chapters.visible()


# ----------------------------------------------------------- novel creation
@login_required
def create_novel(request):
    if request.method == "POST":
        form = NewNovelForm(request.POST, request.FILES)
        if form.is_valid():
            novel = Novel.objects.create(
                title=form.cleaned_data["title"],
                description=text_to_html(form.cleaned_data["description"]),
                novel_image=form.cleaned_data["novel_image"],
                user=request.user,
            )
            novel.genres.set(form.cleaned_data["genres"])
            cache.delete("home")
            return HttpResponseRedirect(reverse("novel", kwargs={"id": novel.id}))
        return render(
            request, "novel/create_novel.html", {"form": form, "errors": form.errors}
        )
    return render(request, "novel/create_novel.html", {"form": NewNovelForm()})


@login_required
def edit_novel(request, id):
    novel = get_object_or_404(Novel, pk=id)
    if not _can_manage(novel, request.user):
        raise PermissionDenied

    if request.method == "POST":
        form = NewNovelForm(request.POST, request.FILES, novel=novel)
        if form.is_valid():
            novel.title = form.cleaned_data["title"]
            novel.description = text_to_html(form.cleaned_data["description"])
            if form.cleaned_data["novel_image"]:
                novel.novel_image = form.cleaned_data["novel_image"]
            novel.save()
            novel.genres.set(form.cleaned_data["genres"])
            _audit(request, novel, novel.user_id, change, CHANGE, "Edit novel on the main site")
            cache.delete("home")
            return HttpResponseRedirect(reverse("novel", kwargs={"id": id}))
        return render(
            request,
            "novel/create_novel.html",
            {"form": form, "edit": True, "errors": form.errors},
        )

    form = NewNovelForm(
        novel=novel,
        initial={
            "title": novel.title,
            "description": html_to_text(novel.description),
            "genres": novel.genres.all(),
        },
    )
    return render(request, "novel/create_novel.html", {"form": form, "edit": True})


@login_required
def create_chapter(request, id):
    novel = get_object_or_404(Novel, pk=id)
    if not _can_manage(novel, request.user):
        raise PermissionDenied

    if request.method == "POST":
        form = NewChapterForm(request.POST)
        if form.is_valid():
            if novel.chapters.filter(num=form.cleaned_data["num"]).exists():
                form.add_error(
                    "num", "This novel already has a chapter with that number."
                )
            else:
                chapter = Chapter.objects.create(
                    num=form.cleaned_data["num"],
                    content=text_to_html(form.cleaned_data["content"]),
                    title=form.cleaned_data["title"],
                    novel=novel,
                    is_draft=form.cleaned_data["is_draft"],
                    publish_at=form.cleaned_data["publish_at"],
                    notified=False,  # notify_if_due sends it once the chapter is readable
                )
                notify_if_due(chapter)
                _audit(request, chapter, novel.user_id, ADDITION, "Added chapter on the main site")
                cache.delete("home")
                return HttpResponseRedirect(
                    reverse("chapter", kwargs={"id": chapter.id})
                )
        return render(
            request, "novel/create_chapter.html", {"form": form, "errors": form.errors}
        )

    last = novel.chapters.order_by("-num").first()
    form = NewChapterForm(initial={"num": last.num + 1 if last else 1})
    return render(request, "novel/create_chapter.html", {"form": form})


@login_required
def edit_chapter(request, id):
    chapter = get_object_or_404(Chapter.objects.select_related("novel"), pk=id)
    if not _can_manage(chapter.novel, request.user):
        raise PermissionDenied

    context = {"edit": True, "id": chapter.id}
    if request.method == "POST":
        form = NewChapterForm(request.POST)
        if form.is_valid():
            clash = chapter.novel.chapters.filter(num=form.cleaned_data["num"]).exclude(
                pk=chapter.pk
            )
            if clash.exists():
                form.add_error(
                    "num", "This novel already has a chapter with that number."
                )
            else:
                chapter.title = form.cleaned_data["title"]
                chapter.num = form.cleaned_data["num"]
                chapter.content = text_to_html(form.cleaned_data["content"])
                chapter.is_draft = form.cleaned_data["is_draft"]
                chapter.publish_at = form.cleaned_data["publish_at"]
                chapter.save()
                notify_if_due(chapter)
                _audit(request, chapter, chapter.novel.user_id, CHANGE, "Edited chapter on the main site")# fires only if this edit just made it readable
                cache.delete("home")
                return HttpResponseRedirect(
                    reverse("chapter", kwargs={"id": chapter.id})
                )
        return render(
            request,
            "novel/create_chapter.html",
            {**context, "form": form, "errors": form.errors},
        )

    form = NewChapterForm(
        initial={
            "title": chapter.title,
            "num": chapter.num,
            "content": html_to_text(chapter.content),
            "is_draft": chapter.is_draft,
            "publish_at": chapter.publish_at,
        }
    )
    return render(request, "novel/create_chapter.html", {**context, "form": form})


@require_POST
@login_required
def delete(request, view, id):
    if view == "novel":
        target = get_object_or_404(Novel, pk=id)
        novel = target
    elif view == "chapter":
        target = get_object_or_404(Chapter.objects.select_related("novel"), pk=id)
        novel = target.novel
    else:
        raise Http404
    if not _can_manage(novel, request.user):
        raise PermissionDenied
    owner = novel.user

    novel_id = target.novel_id if view == "chapter" else None
    _audit(request, target, novel.user_id, DELETION, f"Deleted {view} on the main site")
    target.delete()
    cache.delete("home")
    cache.delete(f"similar:{novel.pk}")

    if view == "novel":
        if owner is None:
            return HttpResponseRedirect(reverse(("index")))
        return HttpResponseRedirect(
            reverse("profile", kwargs={"username": owner.username})
        )
    return HttpResponseRedirect(
        reverse("chapters", kwargs={"id": novel_id, "page_nr": 1})
    )


# ---------------------------------------------------------------- searching
@rate_limited("search", 120, 60, methods=("GET",), json=True)
def search(request, page_nr=0):
    query = request.GET.get("q", "").strip()
    found = (
        Novel.objects.filter(title__icontains=query) if query else Novel.objects.none()
    )

    if page_nr == 0:
        return JsonResponse(
            [{"id": n.id, "title": n.title} for n in found[:10]], safe=False
        )

    paginator = Paginator(found, 10)
    try:
        current = paginator.page(page_nr)
    except EmptyPage:
        return HttpResponseRedirect(reverse("index"))

    return render(
        request,
        "novel/search.html",
        {
            "query": query,
            "num": list(range(1, paginator.num_pages + 1)),
            "current": page_nr,
            "novels": [novel.serialize(request.user) for novel in current.object_list],
            "last": paginator.num_pages,
        },
    )


# ----------------------------------------------------------------- comments
@rate_limited("compose", 30, 60, json=True)
@require_POST
def compose(request, page):
    if not request.user.is_authenticated:
        return _login_required_json()
    if page not in ("novel", "chapter"):
        raise Http404
    data = _json_body(request)
    try:
        text = clean_comment(data)
        target_id = int(data.get("id"))
    except (ValueError, TypeError):
        return JsonResponse(
            {"error": "Comment can not be empty or invalid"}, status=400
        )

    if page == "novel":
        post = Comment(
            user=request.user,
            comment=text,
            novel=get_object_or_404(Novel, pk=target_id),
        )
    else:
        post = Comment(
            user=request.user,
            comment=text,
            chapter=get_object_or_404(Chapter, pk=target_id),
        )
    post.save()
    return JsonResponse({"message": "Comment successfully saved"}, status=201)


@rate_limited("reply", 30, 60, json=True)
@require_POST
def reply(request, id):
    if not request.user.is_authenticated:
        return _login_required_json()
    parent = get_object_or_404(Comment, pk=id)
    try:
        text = clean_comment(_json_body(request))
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    Comment.objects.create(user=request.user, comment=text, parent_comment=parent)
    return JsonResponse({"message": "Comment successfully saved"}, status=201)


def comments(request, view, page_id, page_nr):
    if view == "novel":
        get_object_or_404(Novel, pk=page_id)
        found = Comment.objects.filter(novel_id=page_id)
    elif view == "chapter":
        get_object_or_404(Chapter, pk=page_id)
        found = Comment.objects.filter(chapter_id=page_id)
    else:
        raise Http404

    paginator = Paginator(found.select_related("user").order_by("-id"), 10)
    try:
        current = paginator.page(page_nr)
    except EmptyPage:
        return JsonResponse({"error": "No such page"}, status=404)

    return JsonResponse(
        {
            "num": list(range(1, paginator.num_pages + 1)),
            "current": page_nr,
            "comments": [c.serialize(request.user) for c in current.object_list],
            "user": request.user.is_authenticated,
        }
    )


def _react(request, id, add_to, remove_from):
    """Shared like/dislike toggle: choosing one removes the opposite choice."""
    if not request.user.is_authenticated:
        return _login_required_json()
    comment = get_object_or_404(Comment, pk=id)
    chosen, opposite = getattr(comment, add_to), getattr(comment, remove_from)
    if chosen.filter(pk=request.user.pk).exists():
        chosen.remove(request.user)
    else:
        opposite.remove(request.user)
        chosen.add(request.user)
    return JsonResponse({"message": "Updated"})


@require_POST
def like(request, id):
    return _react(request, id, "like", "dislike")


@require_POST
def dislike(request, id):
    return _react(request, id, "dislike", "like")


def edit_comments(request, id):
    if request.method != "PUT":
        return JsonResponse({"error": "PUT request required"}, status=405)
    if not request.user.is_authenticated:
        return _login_required_json()

    comment = get_object_or_404(Comment, pk=id)
    if comment.user != request.user:
        return JsonResponse({"error": "Not allowed to edit comment"}, status=403)
    try:
        text = clean_comment(_json_body(request))
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    comment.comment = text
    comment.save(update_fields=["comment"])
    return JsonResponse({"success": "Comment updated"})


@require_POST
@login_required
def delete_comment(request, id):
    comment = get_object_or_404(Comment, pk=id)
    if comment.user != request.user:
        raise PermissionDenied
    comment.delete()
    return HttpResponseRedirect(
        reverse("profile", kwargs={"username": request.user.username})
    )


# -------------------------------------------------------------- browsing
def _with_average(queryset):
    return queryset.annotate(avg_rating=Avg("novel_ratings__average_rating"))


def _continue_reading(user, limit=6):
    """The novels this reader is part-way through, most recent first.

    Kept out of the cached home context because it is different for every user.
    ``last_read`` stores one Bookmark with a chapter per novel.
    """
    if not user.is_authenticated:
        return []
    last_num = (
        Chapter.objects.visible()
        .filter(novel=OuterRef("novel"))
        .order_by("-num")
        .values("num")[:1]
    )
    saved = (
        Bookmark.objects.filter(user=user, chapter__isnull=False)
        .select_related("novel", "chapter")
        .annotate(last_num=Subquery(last_num))
        .order_by("-id")[:limit]
    )
    items = []
    for entry in saved:
        if not entry.chapter.is_visible():
            continue
        last = entry.last_num or entry.chapter.num
        percent = min(100, round(entry.chapter.num * 100 / last)) if last else 0
        items.append(
            {
                "novel": entry.novel,
                "chapter": entry.chapter,
                "percent": percent,
                "caught_up": entry.chapter.num >= last,
            }
        )
    return items


def index(request):
    context = cache.get("home")
    if context is None:
        novels = _with_average(Novel.objects.all())
        context = {
            "lastest": [novel.serialize(request.user) for novel in novels.order_by("-date")[:9]],
            "popular": [novel.serialize(request.user) for novel in novels.order_by("-views")[:9]],
            "recent_chapters": list(
                Chapter.objects.visible().select_related("novel").order_by("-id")[:100]
            ),
        }
        cache.set("home", context, 60)
    context = {**context, "continue_reading": _continue_reading(request.user)}
    return render(request, "novel/index.html", context)


def novels_view(request, order, page_nr):
    if order not in NOVEL_ORDERINGS:
        raise Http404

    queryset = Novel.objects.all()
    filters = {}
    genre_id = request.GET.get("genre", "")
    if genre_id.isdigit():
        genre_id = int(genre_id)
        queryset = queryset.filter(genres__id=genre_id)
        filters["genre"] = genre_id
    else:
        genre_id = None
    status = request.GET.get("status", "")
    if status in ("completed", "ongoing"):
        queryset = queryset.filter(status=(status == "completed"))
        filters["status"] = status
    else:
        status = ""

    queryset = _with_average(queryset)
    if order == "-avg_rating":
        queryset = queryset.order_by(F("avg_rating").desc(nulls_last=True), "-id")
    elif order == "-updated":
        newest_chapter = (
            Chapter.objects.filter(novel=OuterRef("pk"))
            .order_by("-date")
            .values("date")[:1]
        )
        queryset = queryset.annotate(updated=Subquery(newest_chapter)).order_by(
            F("updated").desc(nulls_last=True), "-id"
        )
    else:
        queryset = queryset.order_by(order)

    cache_key = f"novels:{order}:{page_nr}:{genre_id or 0}:{status or 'any'}"
    context = cache.get(cache_key)
    if context is None:
        paginator = Paginator(queryset, 100)
        try:
            current = paginator.page(page_nr)
        except EmptyPage:
            return HttpResponseRedirect(reverse("index"))
        context = {
            "novels": [novel.serialize(request.user) for novel in current.object_list],
            "num": [
                i for i in range(1, paginator.num_pages + 1) if abs(i - page_nr) < 5
            ],
            "last": paginator.num_pages,
            "title": f"Novels | Page {page_nr}  ",
            "current": page_nr,
            "order": order,
            "genre_id": genre_id,
            "status": status,
            "filter_qs": urlencode(filters),
        }
        cache.set(cache_key, context, LIST_CACHE_SECONDS)
    return render(request, "novel/novels.html", {**context, "genres": _genre_chips()})


def chapters_view(request, id, page_nr):
    novel = get_object_or_404(Novel, pk=id)
    paginator = Paginator(_chapters_for(novel, request.user), 100)
    try:
        current = paginator.page(page_nr)
    except EmptyPage:
        return HttpResponseRedirect(reverse("novel", kwargs={"id": id}))

    return render(
        request,
        "novel/chapters.html",
        {
            "title": f"{novel.title} | Page {page_nr}",
            "chapters": [chapter.serialize() for chapter in current.object_list],
            "last": paginator.num_pages,
            "current": page_nr,
            "num": [
                i for i in range(1, paginator.num_pages + 1) if abs(i - page_nr) < 5
            ],
            "id": id,
            "name": novel.title,
            "is_author": novel.user == request.user,
            "can_manage": _can_manage(novel, request.user)
        },
    )


def novel(request, id):
    novel = get_object_or_404(Novel, pk=id)
    chapters = list(_chapters_for(novel, request.user)[:20])

    last_chapter = None
    has_bookmark = False
    if request.user.is_authenticated:
        saved = Bookmark.objects.filter(user=request.user, novel=novel)
        has_bookmark = saved.filter(chapter=None).exists()
        latest = saved.filter(chapter__isnull=False).order_by("-id").first()
        last_chapter = latest.chapter_id if latest else None

    
    similar = _similar_novels(novel)

    return render(
        request,
        "novel/novel.html",
        {
            "similar": [novel.serialize(request.user) for novel in similar],
            "novel": novel.serialize(request.user),
            "chapters": [chapter.serialize() for chapter in chapters],
            "chapter_id": chapters[0].id if chapters else 0,
            "bookmark": has_bookmark,
            "last_chapter": last_chapter,
        },
    )


def chapter(request, id):
    chap = get_object_or_404(Chapter.objects.select_related("novel"), pk=id)

    visible = chap.is_visible()
    can_manage = _can_manage(chap.novel, request.user)
    if not visible and not can_manage:
        raise Http404 

    if visible:  
        Chapter.objects.filter(pk=chap.pk).update(views=F("views") + 1)
        Novel.objects.filter(pk=chap.novel_id).update(views=F("views") + 1)
        chap.views += 1

    reader_defaults = (
        request.user.reader_settings if request.user.is_authenticated else {}
    )
    return render(
        request,
        "novel/chapter.html",
        {
            "chapter": chap.view(),
            "reader_defaults": reader_defaults,
            "preview": not visible,
            "can_manage": can_manage,
            "is_moderator": can_manage and chap.novel.user_id != request.user.id
        },
    )


def download_epub(request, id):
    from ebooklib import epub

    novel = get_object_or_404(Novel, pk=id)
    chapters = Chapter.objects.visible().filter(novel=novel).order_by("num")

    book = epub.EpubBook()
    book.set_identifier(str(novel.id))
    book.set_title(novel.title)
    book.set_language("en")

    if novel.description:
        intro = epub.EpubHtml(
            title="Description", file_name="description.xhtml", lang="en"
        )
        intro.content = f"<h1>Description</h1>{novel.description}"
        book.add_item(intro)
        book.toc.append(epub.Link("description.xhtml", "Description", "description"))
        book.spine.append(intro)

    if novel.novel_image:
        try:
            novel.novel_image.open("rb")
            book.set_cover(novel.novel_image.name, novel.novel_image.read())
        except Exception:
            pass  # a missing cover must not stop the download
        finally:
            novel.novel_image.close()

    for chapter in chapters:
        content = chapter.content
        if "window.pubfuturetag" in content:
            content = text_to_html(html_to_text(content))  # strip scraped ad scripts
        item = epub.EpubHtml(title=chapter.title, file_name=f"chap_{chapter.id}.xhtml")
        item.content = f"<h1>{escape(chapter.title)}</h1>{content}"
        book.add_item(item)
        book.toc.append(item)
        book.spine.append(item)

    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())

    response = HttpResponse(content_type="application/epub+zip")
    response["Content-Disposition"] = content_disposition_header(
        True, safe_filename(novel.title, "epub")
    )
    epub.write_epub(response, book)
    return response


# -------------------------------------------------------- authentication
def _safe_next(request, value):
    allowed = url_has_allowed_host_and_scheme(
        value, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    )
    return value if value and allowed else reverse("index")


@rate_limited("login", 10, 60)
def login_view(request):
    next_url = request.POST.get("next") or request.GET.get("next") or ""
    if request.method == "POST":
        user = authenticate(
            request,
            username=request.POST.get("username", ""),
            password=request.POST.get("password", ""),
        )
        if user is not None:
            login(request, user)
            return HttpResponseRedirect(_safe_next(request, next_url))
        return render(
            request,
            "novel/login.html",
            {"message": "Invalid username and/or password", "next": next_url},
        )
    return render(request, "novel/login.html", {"next": next_url})


def logout_view(request):
    logout(request)
    return HttpResponseRedirect(reverse("index"))


@rate_limited("register", 10, 3600)
def register(request):
    if request.method != "POST":
        return render(request, "novel/register.html")

    username = request.POST.get("username", "").strip()
    email = request.POST.get("email", "").strip()
    password = request.POST.get("password", "")
    confirmation = request.POST.get("confirmation", "")

    def fail(message):
        return render(request, "novel/register.html", {"message": message})

    if not username:
        return fail("Choose a username")
    if password != confirmation:
        return fail("Passwords must match")
    if User.objects.filter(username__iexact=username).exists():
        return fail("Username already taken")
    try:
        
        validate_password(password, User(username=username, email=email))
    except ValidationError as exc:
        return fail(" ".join(exc.messages))

    user = User.objects.create_user(username, email, password)
    login(request, user)
    return HttpResponseRedirect(reverse("index"))


# ------------------------------------------------------------------- PWA
@cache_control(max_age=86400)
def manifest(request):
    """Web app manifest: lets phones install Genesis to the home screen."""
    data = {
        "name": "Genesis",
        "short_name": "Genesis",
        "description": "Read web novels anywhere.",
        "start_url": reverse("index"),
        "scope": "/",
        "display": "standalone",
        "background_color": "#14141f",
        "theme_color": "#14141f",
        "icons": [
            {
                "src": static("novel/icons/icon-192.png"),
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any",
            },
            {
                "src": static("novel/icons/icon-512.png"),
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any",
            },
            {
                "src": static("novel/icons/maskable-512.png"),
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "maskable",
            },
        ],
    }
    return JsonResponse(data, content_type="application/manifest+json")


def service_worker(request):
    """Served from the site root so its scope covers every page."""
    response = render(
        request,
        "novel/sw.js",
        {
            "precache": [
                reverse("offline"),
                static("novel/styles.css"),
                static("novel/icons/icon-192.png"),
            ],
            "offline_url": reverse("offline"),
            "static_prefix": static(""),
            "media_prefix": settings.MEDIA_URL,
        },
        content_type="application/javascript",
    )
    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-cache"  
    return response


@cache_control(max_age=86400)
def offline(request):
    return render(request, "novel/offline.html")


# ------------------------------------------------- follows and notifications
@require_POST
@login_required
def follow(request, username):
    """Follow or unfollow an author (a plain form post, so it works without JavaScript)."""
    author = get_object_or_404(User, username=username)
    if author != request.user:
        existing = Follow.objects.filter(user=request.user, author=author)
        if existing.exists():
            existing.delete()
        else:
            Follow.objects.create(user=request.user, author=author)
    return HttpResponseRedirect(reverse("profile", kwargs={"username": username}))


@login_required
def notifications(request):
    items = list(
        Notification.objects.filter(user=request.user).select_related(
            "novel", "chapter"
        )[:50]
    )
    items = [
        n for n in items if n.chapter.is_visible()
    ]  # skip chapters since hidden by the author
    new_ids = {n.id for n in items if not n.read}
    # Mark as read *before* rendering so the header bell shows zero on this page.
    Notification.objects.filter(user=request.user, read=False).update(read=True)
    return render(
        request, "novel/notifications.html", {"items": items, "new_ids": new_ids}
    )


@require_POST
@login_required
def clear_notifications(request):
    Notification.objects.filter(user=request.user).delete()
    return HttpResponseRedirect(reverse("notifications"))


# ------------------------------------------------------- history, dashboard
@login_required
def history(request):
    entries = (
        Bookmark.objects.filter(user=request.user, chapter__isnull=False)
        .select_related("novel", "chapter")
        .order_by("-id")[:100]
    )
    return render(
        request,
        "novel/history.html",
        {"entries": [e for e in entries if e.chapter.is_visible()]},
    )


@require_POST
@login_required
def clear_history(request):
    Bookmark.objects.filter(user=request.user, chapter__isnull=False).delete()
    return HttpResponseRedirect(reverse("history"))


@login_required
def dashboard(request):
    """Numbers for the author's own novels. One query per list, no per-row queries."""
    chapter_views = (
        Chapter.objects.filter(novel=OuterRef("pk"))
        .order_by()
        .values("novel")
        .annotate(total=Sum("views"))
        .values("total")
    )
    novels = list(
        Novel.objects.filter(user=request.user)
        .annotate(
            rating=Avg("novel_ratings__average_rating"),
            rating_count=Count("novel_ratings", distinct=True),
            saves=Count(
                "bookmark", filter=Q(bookmark__chapter__isnull=True), distinct=True
            ),
            comment_count=Count("novel_comments", distinct=True),
            chapter_count=Count("chapters", distinct=True),
            chapter_views=Subquery(chapter_views),
        )
        .order_by("-id")
    )
    mine = Chapter.objects.filter(novel__user=request.user)
    now_visible = mine.visible()
    return render(
        request,
        "novel/dashboard.html",
        {
            "novels": novels,
            "total_views": sum(n.chapter_views or 0 for n in novels),
            "total_saves": sum(n.saves for n in novels),
            "followers": request.user.followers.count(),
            "drafts": mine.filter(is_draft=True).count(),
            "scheduled": mine.filter(is_draft=False)
            .exclude(pk__in=now_visible.values("pk"))
            .count(),
            "top_chapters": list(
                now_visible.select_related("novel").order_by("-views")[:5]
            ),
        },
    )


# --------------------------------------------------- saved reading settings
@rate_limited("reader-settings", 60, 60, json=True)
@require_POST
def reader_settings(request):
    """Remember the reader's preferences on their account (browser storage stays the primary copy)."""
    if not request.user.is_authenticated:
        return _login_required_json()
    data = _json_body(request)
    try:
        cleaned = clean_reader_settings(data)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    request.user.reader_settings = cleaned
    request.user.save(update_fields=["reader_settings"])
    return JsonResponse(cleaned)
