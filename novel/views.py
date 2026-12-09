import json
from os.path import exists

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.cache import cache
from django.core.paginator import EmptyPage, Paginator
from django.db import transaction
from django.db.models import Avg, Count, F
from django.http import Http404, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render 
from django.urls import reverse
from django.utils.html import escape 
from django.utils.http import content_disposition_header, url_has_allowed_host_and_scheme 
from django.views.decorators.http import require_POST

from novel.forms import EditProfileForm, NewChapterForm, NewNovelForm
from novel.helpers import (
        clean_comment,
        html_to_text,
        parse_rating,
        safe_filename,
        text_to_html
        )
from novel.models import Bookmark, Chapter, Comment, Novel, Rating, User

NOVEL_ORDERINGS = {"title", "-title", "id", "-id", "views", "-views", "date", "-date"}

def _json_body(request):
    try:
        data = json.loads(request.body or b"null")
    except ValueError:
        return None

    return data if isinstance(data, dict) else None


def _login_required_json():
    return JsonResponse({"error": "You must log in first"}, status=401)


# ------------------------------------------------------------------------------------------------------- ratings

def _rating_summary(novel: Novel, user: User):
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
    summary["madeRating"] = (not user.is_authenticated) or novel.novel_ratings.filter(user=user).exists()
    return summary

def rating(request, id):
    novel: Novel = get_object_or_404(Novel, pk=id)

    if request.method == "POST":
        if not request.user.is_authenticated:
            return _login_required_json()
        if novel.novel_ratings.filter(user=request.user).exists():
            return JsonResponse({"error": "Already made a rating"}, status=403)
        try:
            scores, average = parse_rating(_json_body(request))
        except ValueError as e:
            return JsonResponse({"error": str(e)}, status=400)
        Rating.objects.create(
                novel=novel, user=request.user, average_rating=average, **scores
                )
    return JsonResponse(_rating_summary(novel, request.user))

# ---------------------------------------------------------------------------------------------- users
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
                {"form": form, "errors": form.errors}
                )
    return render(request, "novel/edit_profile.html", {"form": EditProfileForm(instance=user)})

@login_required()
def bookmarks(request):
    novels = Bookmark.objects.filter(user=request.user, chapter=None).select_related("novel")

    return render(
        request,
        "novel/bookmarks.html",
        {"novels": [b.novel.serialize(request.user) for b in novels if b.novel]},
    )


@require_POST
def bookmark(request, id):
    """Toggle a novel in the reader's bookmarks"""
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
    chapter = get_object_or_404(Chapter, pk=chapter_id, novel_id=novel_id)

    with transaction.atomic():
        Bookmark.objects.filter(user=request.user, novel_id=novel_id, chapter__isnull=False).delete()
        Bookmark.objects.create(user=request.user, novel_id=novel_id, chapter=chapter)
    return JsonResponse({"message": "Success"})

# ---------------------------------------------------------------------------------------------- chapter and novel creation
@login_required
def create_chapter(request, id):
    novel = get_object_or_404(Novel, pk=id)
    if novel.user != request.user:
        raise PermissionDenied

    if request.method == "POST":
        form = NewChapterForm(request.POST)

        if form.is_valid():
            if novel.chapters.filter(num=form.cleaned_data["num"]).exists():
                form.add_error("num", "This novel already has chapter with that number")
            else:
                chapter = Chapter.objects.create(
                    num=form.cleaned_data["num"],
                    content=text_to_html(form.cleaned_data["content"]),
                    title=form.cleaned_data["title"],
                    novel=novel,
                )
                cache.delete("home")

                return HttpResponseRedirect(reverse("chapter", kwargs={"id": chapter.id}))

        return render(
                request, "novel/create_chapter.html", {"form": form, "errors": form.errors}
                )

    last = novel.chapters.order_by("-num").first()
    form = NewChapterForm(initial={"num": last.num + 1 if last else 1})
    return render(request, "novel/create_chapter.html", {"form": form})


@login_required
def edit_chapter(request, id):
    chapter = get_object_or_404(Chapter, pk=id)

    if chapter.novel.user != request.user:
        raise PermissionDenied
    
    context = {"edit": True, "id": chapter.id}
    if request.method == "POST":
        form = NewChapterForm(request.POST)

        if form.is_valid():
            clash = chapter.novel.chapters.filter(num=form.cleaned_data["num"]).exclude(pk=chapter.pk)
            if clash.exists():
                form.add_error("num", "This novel already has a chapter with that number.")
            else:
                chapter.title = form.cleaned_data["title"]
                chapter.num = form.cleaned_data["num"]
                chapter.content = text_to_html(form.cleaned_data["content"])

                chapter.save()
                cache.delete("home")
                return HttpResponseRedirect(reverse("chapter", kwargs={"id": chapter.id}))
        return render(
                request,
                "novel/create_chapter.html",
                {**context, "form": form, "errors": form.errors}
                )

        
    return render(
        request,
        "novel/create_chapter.html",
        {
            **context,
            "form": NewChapterForm(
                initial={
                    "title": chapter.title,
                    "num": chapter.num,
                    "content": html_to_text(chapter.content),
                }
            ),
        },
    )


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

        return render(request, "novel/create_novel.html", {"form": form, "errors": form.errors})

    return render(request, "novel/create_novel.html", {"form": NewNovelForm()})


@login_required
def edit_novel(request, id):
    novel = get_object_or_404(Novel, pk=id)
    if novel.user != request.user:
        raise PermissionDenied

    if request.method == "POST":
        form = NewNovelForm(request.POST, request.FILES)

        if form.is_valid():
            novel.title = form.cleaned_data["title"]
            novel.description = text_to_html(form.cleaned_data["description"])
            if form.cleaned_data["novel_image"]:
                novel.novel_image = form.cleaned_data["novel_image"]
            novel.save()
            novel.genres.set(form.cleaned_data["genres"])
            cache.delete("home")
            return HttpResponseRedirect(reverse("novel", kwargs={"id": id}))
        return render(request, "novel/create_novel.html", {"form": form, "edit": True, "errors": form.errors})
    
    return render(
        request,
        "novel/create_novel.html",
        {
            "form": NewNovelForm(
                initial={
                    "title": novel.title,
                    "description": html_to_text(novel.description),
                    "genres": novel.genres.all(),
                }
            ),
            "edit": True,
        },
    )


@require_POST
@login_required
def delete(request, view, id):
    if view == "novel":
        target = get_object_or_404(Novel, pk=id)
        owner = target.user
    elif view == "chapter":
        target = get_object_or_404(Chapter, pk=id)
        owner = target.novel.user

    else:
        raise Http404
    if request.user == owner:
        raise PermissionDenied

    novel_id = target.novel_id if view == "chapter" else None
    target.delete()
    cache.delete("home")

    if view == "novel":
        return HttpResponseRedirect(reverse("profile", kwargs={"username": owner.username}))
    return HttpResponseRedirect(reverse("chapters", kwargs={"id": novel_id, "page_nr": 1}))

# ------------------------------------------------------------------------------------------- searching
def search(request, page_nr=0):
    query = request.GET.get("q", "").strip()
    found = Novel.objects.filter(title__icontains=query) if query else Novel.objects.none()

    if page_nr == 0:
        return JsonResponse(
                [{"id": n.id, "title": n.title for n in found[:10]}], safe=False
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
                "last": paginator.num_pages
            },
        )
    

# ------------------------------------------------------------------------------------------ comments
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
    except (TypeError, ValueError):
        return JsonResponse({"error": "Comment can not be empty or invalid."}, status=400)
    
    if page == "novel":
        post = Comment(user=request.user, comment=text, novel=get_object_or_404(Novel, pk=target_id))
    else:
        post = Comment(user=request.user, comment=text, chapter=get_object_or_404(Chapter, pk=target_id))
    post.save()
    return JsonResponse({"message": "Comment successfully saved"}, status=201)


@require_POST
def reply(request, id):
    if not request.user.is_authenticated:
        return _login_required_json()
    parent = get_object_or_404(Comment, pk=id)
    try:
        text = clean_comment(_json_body(request))
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)
    Comment.objects.create(user=request.user, comment=text, parent_comment=parent)
    return JsonResponse({"message": "Comment successfully saved"}, status=201)


def comments(request, view, page_id, page_nr):
    comments = (
        Comment.objects.filter(novel=get_object_or_404(Novel, pk=page_id))
        if view == "novel"
        else Comment.objects.filter(chapter=get_object_or_404(Chapter, pk=page_id))
    )

    c = Paginator(comments.order_by("-id"), 10)
    try:
        current_comments = c.page(page_nr)
    except EmptyPage:
        return JsonResponse({"error": "No such page"}, status=404)

    return JsonResponse(
        {
            "num": list(range(1, c.num_pages + 1)),
            "current": page_nr,
            "comments": [
                comment.serialize(request.user)
                for comment in current_comments.object_list
            ],
            "user": request.user.is_authenticated,
        }
    )


def _react(request, id, add_to, remove_from):
    if not request.user.is_authenticated:
        return _login_required_json()
    comment = get_object_or_404(Comment, pk=id)
    choosen, opposite = getattr(comment, add_to), getattr(comment, remove_from)
    if choosen.filter(pk=request.user.pk).exists():
        choosen.remove(request.user)
    else:
        opposite.remove(request.user)
        choose.add(request.user)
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
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)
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

# ------------------------------------------------------------------------------------------------------- browsing
def index(request):
    lastest = cache.get("lastest")
    popular = cache.get("popular")
    chapters = cache.get("lastest_chapters")
    novels = cache.get("novels")

    if not lastest or not popular or not chapters or not novels:
        novels = Novel.objects.all()
        lastest = novels.order_by("-date")[:9]
        popular = novels.order_by("-views")[:9]
        chapters = Chapter.objects.all().order_by("-id")[:100]
        cache.set("novels", novels)
        cache.set("lastest", lastest)
        cache.set("popular", popular)
        cache.set("lastest_chapters", chapters)
    return render(
        request,
        "novel/index.html",
        {
            "recent_chapters": chapters,
            "lastest": lastest,
            "popular": popular,
        },
    )


def novels_view(request, order, page_nr):
    try:
        novels = cache.get("novels")

        if not novels:
            novels = Novel.objects.all()
            print("here")
            cache.set("novels", novels)

        if "title" not in order:
            novels = novels.order_by(order)
        n = Paginator(novels, 100)
        current_novels = n.page(page_nr)

        return render(
            request,
            "novel/novels.html",
            {
                "novels": current_novels.object_list,
                "num": [i for i in range(1, n.num_pages + 1) if abs(i - page_nr) < 5],
                "last": n.num_pages,
                "title": f"Novels | Page {page_nr}  ",
                "current": page_nr,
                "order": order,
            },
        )

    except EmptyPage:
        return HttpResponseRedirect(reverse(index))


def download_epub(request, id):
    novel = get_object_or_404(Novel, pk=id)
    chapters = Chapter.objects.filter(novel=novel).order_by("num")

    response = HttpResponse(content_type="application/epub+zip")
    response["Content-Disposition"] = f'attachment; filename="{novel.title}.epub"'

    from ebooklib import epub

    book = epub.EpubBook()

    book.set_identifier(str(novel.id))
    book.set_title(novel.title)
    book.set_language("en")

    if novel.description:
        des = epub.EpubHtml(
            title="Description", file_name="description.xhtml", lang="en"
        )
        des.content = f"<h1>Description</h1><p>{novel.description}</p>"
        book.add_item(des)
        book.toc.append(epub.Link("description.xhtml", "Description", "description"))
        book.spine.append(des)

    if novel.novel_image:
        novel.novel_image.open('rb')
        try:
            book.set_cover(novel.novel_image.name, novel.novel_image.read())
        except Exception as e:
            print(f"Could not set cover image: {e}")

        finally:
            novel.novel_image.close()



    
    for chapter in chapters:
        c = epub.EpubHtml(title=chapter.title, file_name=f"{chapter.num}.xhtml")
        c.content = f"<h1>{chapter.title}</h1><p>{text_to_html(chapter.content) if 'window.pubfuturetag' in chapter.content else chapter.content}</p>"
        book.add_item(c)
        book.toc.append(c)
        book.spine.append(c)

    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    epub.write_epub(response, book)

    return response


def chapters_view(request, id, page_nr):
    try:
        n = cache.get(f"novel_{id}")
        chapters = cache.get(f"chapters_{id}")

        if not chapters or not n:
            n = get_object_or_404(Novel, pk=id)
            chapters = Chapter.objects.filter(novel=n)

            cache.set(f"novel_{id}", n)
            cache.set(f"chapters_{id}", chapters)

        c = Paginator(chapters, 100)
        current_chapters = c.page(page_nr)

        return render(
            request,
            "novel/chapters.html",
            {
                "title": f"{n.title} | Page {page_nr}",
                "chapters": [
                    chapter.serialize() for chapter in current_chapters.object_list
                ],
                "last": c.num_pages,
                "current": page_nr,
                "num": [i for i in range(1, c.num_pages + 1) if abs(i - page_nr) < 5],
                "id": id,
                "name": n.title,
                "is_author": n.user == request.user,
            },
        )
    except EmptyPage:
        return HttpResponseRedirect(reverse(novel, kwargs={"id": id}))


def novel(request, id):
    novel = cache.get(f"novel_{id}")
    chapters = cache.get(f"chapters_{id}")
    rating = cache.get(f"rating_{id}")

    if not novel or not chapters:
        novel = get_object_or_404(Novel, pk=id)
        chapters = Chapter.objects.filter(novel=novel)

        cache.set(f"novel_{id}", novel)
        cache.set(f"chapters_{id}", chapters)

    chapters = chapters[:20]

    if len(novel.novel_ratings.all()) > 0 and not rating:
        rating = {
            "story": fmean(
                [
                    rating.story if rating.story else 0
                    for rating in novel.novel_ratings.all()
                ]
            ),
            "characters": fmean(
                [
                    rating.characters if rating.characters else 0
                    for rating in novel.novel_ratings.all()
                ]
            ),
            "world": fmean(
                [
                    rating.world if rating.world else 0
                    for rating in novel.novel_ratings.all()
                ]
            ),
            "writing": fmean(
                [
                    rating.writing if rating.writing else 0
                    for rating in novel.novel_ratings.all()
                ]
            ),
            "average": fmean(
                [
                    rating.average_rating if rating.average_rating else 0
                    for rating in novel.novel_ratings.all()
                ]
            ),
        }
        cache.set(f"rating_{id}", rating, 300)

    last_chapter = None

    if request.user.is_authenticated:
        try:
            b = Bookmark.objects.get(
                user=request.user, novel=novel, chapter__isnull=False
            )
            last_chapter = b.chapter.id if b else None
            print(last_chapter)
        except Exception:
            print(None)
    
    return render(
        request,
        "novel/novel.html",
        {
            "novel": novel.serialize(request.user),
            "chapters": [chapter.serialize() for chapter in chapters],
            "chapter_id": chapters[0].id if chapters else 0,
            "bookmark": (
                True
                if request.user.is_authenticated and Bookmark.objects.filter(user=request.user, novel=novel, chapter=None)
                else False
            ),
            "last_chapter": last_chapter,
            "rating": rating if len(novel.novel_ratings.all()) > 0 else {},
        },
    )


def chapter(request, id):
    chap = cache.get(f"chapter_{id}")

    if chap:
        novel = cache.get(f"novel_{chap.novel.id}")
    else:
        chap = get_object_or_404(Chapter, pk=id)
        novel = get_object_or_404(Novel, pk=chap.novel.id)

        cache.set(f"chapter_{id}", chap, 300)
        cache.set(f"novel_{novel.id}", novel)

    novel.views += 1
    chap.views += 1

    novel.save()
    chap.save()
    return render(
        request,
        "novel/chapter.html",
        {
            "chapter": chap.view(),
        },
    )


def login_view(request):
    if request.method == "POST":
        username = request.POST["username"]
        password = request.POST["password"]
        user = authenticate(request, username=username, password=password)

        if user is not None:
            login(request, user)
            return HttpResponseRedirect(reverse("index"))
        else:
            return render(
                request,
                "novel/login.html",
                {"message": "Invalid username and/or password"},
            )
    else:
        return render(request, "novel/login.html")


def logout_view(request):
    logout(request)
    return HttpResponseRedirect(reverse("index"))


def register(request):
    if request.method == "POST":
        username = request.POST["username"]
        email = request.POST["email"]

        password = request.POST["password"]
        confirmation = request.POST["confirmation"]

        if password != confirmation:
            return render(
                request, "novel/register.html", {"message": "Passwords must match"}
            )

        try:
            user = User.objects.create_user(username, email, password)
            user.save()
        except IntegrityError:
            return render(
                request, "novel/register.html", {"message": "Username already taken"}
            )
        login(request, user)
        return HttpResponseRedirect(reverse("index"))
    else:
        return render(request, "novel/register.html")



