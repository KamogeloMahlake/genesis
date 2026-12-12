from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg, Max, Q, Sum
from django.utils import timezone


class User(AbstractUser):
    user_image = models.ImageField(upload_to="user-images/", null=True, blank=True)
    gender = models.CharField(max_length=6, blank=True, null=True)
    date_of_birth = models.DateField(blank=True, null=True)
    location = models.CharField(max_length=100, blank=True, null=True)
    about = models.TextField(blank=True, null=True)
    reader_settings = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return self.username

    def serialize(self, user):
        return {
            "id": self.id,
            "username": self.username,
            "image": (
                self.user_image.url if self.user_image else "/media/placeholder.png"
            ),
            "gender": self.gender if self.gender else "--",
            "date_joined": self.date_joined,
            "comments_count": self.user_comments.count(),
            "comments": [
                comment.serialize(user)
                for comment in self.user_comments.all().order_by("-date")
            ],
            "birthday": self.date_of_birth if self.date_of_birth else "--",
            "location": self.location if self.location else "--",
            "about": self.about,
            "novel_comments": Comment.objects.filter(novel__user=self).count(),
            "total_views": Chapter.objects.filter(novel__user=self).aggregate(
                total=Sum("views")
            )["total"]
            or 0,
            "last_login": self.last_login,
            "is_user": user == self,
        }


class Novel(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="user_created_novels",
        blank=True,
        null=True,
    )
    creator = models.CharField(default="Admin", blank=True, null=True)
    title = models.CharField(max_length=1000, unique=True)
    description = models.TextField(blank=True, null=True)
    date = models.DateTimeField(auto_now_add=True)
    novel_image = models.ImageField(upload_to="novel-images/", blank=True, null=True)
    status = models.BooleanField(default=False)
    views = models.IntegerField(default=0)
    last_chapter_scraped = models.TextField(blank=True, null=True)
    fanfic_id = models.CharField(max_length=100, blank=True, null=True)
    ao3_id = models.CharField(max_length=100, blank=True, null=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return f"{self.title}"

    def serialize(self, user):
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "image": (
                self.novel_image.url if self.novel_image else "/media/placeholder.png"
            ),
            "comments": self.novel_comments.count(),
            "total_comments": Comment.objects.filter(
                Q(novel=self) | Q(chapter__novel=self)
            ).count(),
            "views": self.views,
            "latest_chapter": self.chapters.visible().aggregate(latest=Max("num"))[
                "latest"
            ],
            "tags": [tag.name for tag in self.tags.all()],
            "genres": [genre.name for genre in self.genres.all()],
            "average_rating": self._average_rating(),
            "status": self.status,
            "num": self.chapters.visible().count(),
            "date": self.date,
            "author": self.user.username if self.user else "Unknown",
            "is_author": self.user == user,
            "can_manage": bool(user.is_authenticated and (user.is_superuser or self.user_id == user.id)),
        }

    def _average_rating(self):
        average = self.novel_ratings.aggregate(average=Avg("average_rating"))["average"]
        return round(average, 1) if average is not None else None

    def display_chapters(self):
        return self.chapters.count()

    display_chapters.short_description = "Chapter Count"


class ChapterQuerySet(models.QuerySet):
    def visible(self):
        """Chapters readers may see: not a draft, and not scheduled for later."""
        return self.filter(is_draft=False).filter(
            Q(publish_at__isnull=True) | Q(publish_at__lte=timezone.now())
        )


class Chapter(models.Model):
    title = models.TextField()
    num = models.IntegerField()
    date = models.DateTimeField(auto_now_add=True)
    content = models.TextField()
    novel = models.ForeignKey(Novel, on_delete=models.CASCADE, related_name="chapters")
    views = models.IntegerField(default=0)
    is_draft = models.BooleanField(default=False)
    publish_at = models.DateTimeField(null=True, blank=True)
    notified = models.BooleanField(default=True)

    objects = ChapterQuerySet.as_manager()

    def is_visible(self):
        return not self.is_draft and (
            self.publish_at is None or self.publish_at <= timezone.now()
        )

    def status(self):
        """'draft', 'scheduled' or '' (published)."""
        if self.is_draft:
            return "draft"
        if self.publish_at and self.publish_at > timezone.now():
            return "scheduled"
        return ""

    def display_novel(self):
        return f"{self.novel.title} - {self.novel.id}"

    display_novel.short_description = "Novel"

    class Meta:
        ordering = ["num"]

    def __str__(self):
        return f"{self.title} - {self.novel.title}"

    def serialize(self):
        return {
            "id": self.id,
            "novel_name": self.novel.title,
            "novel_image_url": (
                self.novel.novel_image.url if self.novel.novel_image else None
            ),
            "title": self.title,
            "num": self.num,
            "date": self.date,
            "views": self.views,
            "comments": self.chapter_comments.count(),
            "status": self.status(),
            "publish_at": self.publish_at,
        }

    def view(self):
 
   
        siblings = Chapter.objects.visible().filter(novel_id=self.novel_id)
        previous = (
            siblings.filter(num__lt=self.num)
            .order_by("-num")
            .values_list("id", flat=True)
            .first()
        )
        next = (
            siblings.filter(num__gt=self.num)
            .order_by("num")
            .values_list("id", flat=True)
            .first()
        )

        return {
            "id": self.id,
            "novel_name": self.novel.title,
            "novel_id": self.novel.id,
            "title": self.title,
            "num": self.num,
            "content": self.content,
            "views": self.views,
            "previous": previous,
            "next": next,
            "comments": self.chapter_comments.count(),
        }


class Comment(models.Model):
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="user_comments"
    )
    chapter = models.ForeignKey(
        Chapter,
        on_delete=models.CASCADE,
        related_name="chapter_comments",
        blank=True,
        null=True,
    )
    novel = models.ForeignKey(
        Novel,
        on_delete=models.CASCADE,
        related_name="novel_comments",
        blank=True,
        null=True,
    )
    comment = models.TextField()
    date = models.DateTimeField(auto_now_add=True)
    parent_comment = models.ForeignKey(
        "self", on_delete=models.CASCADE, related_name="replies", null=True, blank=True
    )
    like = models.ManyToManyField(User, related_name="likes", blank=True)
    dislike = models.ManyToManyField(User, related_name="dislikes", blank=True)

    def serialize(self, user):
        return {
            "id": self.id,
            "user": self.user.username,
            "image": (
                self.user.user_image.url
                if self.user.user_image
                else "/media/placeholder.png"
            ),
            "comment": self.comment,
            "date": self.date,
            "likesCount": self.like.count(),
            "dislikesCount": self.dislike.count(),
            "liked": user.is_authenticated and self.like.filter(id=user.id).exists(),
            "disliked": user.is_authenticated
            and self.dislike.filter(id=user.id).exists(),
            "isAuthor": user == self.user,
            "replies": [reply.serialize(user) for reply in self.replies.all()],
            "novel": (
                {"novel": self.novel.title, "id": self.novel.id}
                if self.novel
                else False
            ),
            "chapter": (
                {
                    "chapter": self.chapter.title,
                    "id": self.chapter.id,
                    "novel": self.chapter.novel.title,
                }
                if self.chapter
                else False
            ),
        }


class Tag(models.Model):
    name = models.CharField(max_length=100)
    novel = models.ManyToManyField(Novel, related_name="tags", blank=True)


class Genre(models.Model):
    name = models.CharField(max_length=100)
    novel = models.ManyToManyField(Novel, related_name="genres", blank=True)

    def serialize(self):
        return (self.id, self.name)


class Rating(models.Model):
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="user_ratings"
    )
    novel = models.ForeignKey(
        Novel, on_delete=models.CASCADE, related_name="novel_ratings"
    )
    story = models.PositiveIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(10)]
    )
    writing = models.PositiveIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(10)]
    )
    world = models.PositiveIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(10)]
    )
    characters = models.PositiveIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(10)]
    )
    average_rating = models.PositiveIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(10)]
    )


class Bookmark(models.Model):
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="chapter_bookmarks"
    )
    novel = models.ForeignKey(Novel, on_delete=models.CASCADE, null=True, blank=True)
    chapter = models.ForeignKey(
        Chapter, on_delete=models.CASCADE, null=True, blank=True
    )

    def __str__(self):
        return f"{self.user} - {self.novel or self.chapter}"


class Follow(models.Model):
    """``user`` follows ``author`` and is told about their new chapters."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="following")
    author = models.ForeignKey(User, on_delete=models.CASCADE, related_name="followers")
    date = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "author"], name="unique_follow"),
        ]

    def __str__(self):
        return f"{self.user} follows {self.author}"


class Notification(models.Model):
    """A new chapter for someone who follows the author or bookmarked the novel."""

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="notifications"
    )
    novel = models.ForeignKey(Novel, on_delete=models.CASCADE, related_name="+")
    chapter = models.ForeignKey(Chapter, on_delete=models.CASCADE, related_name="+")
    date = models.DateTimeField(auto_now_add=True)
    read = models.BooleanField(default=False)
    emailed = models.BooleanField(default=False)

    class Meta:
        ordering = ["-date", "-id"]
        indexes = [
            models.Index(fields=["user", "read"], name="novel_notif_user_read_idx")
        ]

    def __str__(self):
        return f"{self.user}: {self.chapter}"
