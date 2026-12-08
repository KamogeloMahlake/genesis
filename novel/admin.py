from django.contrib import admin
from novel.models import Bookmark, Chapter, Comment, Genre, Novel, Rating, Tag, User


class UserAdmin(admin.ModelAdmin):
    list_display = ("id", "username", "gender", "date_of_birth", "location")
    search_fields = ("username", "email")


class NovelAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "title",
        "creator",
        "date",
        "status",
        "views",
        "display_chapters",
        "last_chapter_scraped",
        "fanfic_id",
        "ao3_id",
    )
    search_fields = ("title",)


class ChapterAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "title",
        "display_novel",
        "num",
    )
    list_select_related = ("novel",)
    search_fields = ("title", )

class BookmarkAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "novel", "chapter")
    list_select_related = ("user", "novel", "chapter")


admin.site.register(User, UserAdmin)
admin.site.register(Novel, NovelAdmin)
admin.site.register(Chapter, ChapterAdmin)
admin.site.register(Genre)
admin.site.register(Comment)
admin.site.register(Tag)
admin.site.register(Rating)
admin.site.register(Bookmark, BookmarkAdmin)
