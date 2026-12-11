from django.contrib import admin

from novel.models import (
    Bookmark,
    Chapter,
    Comment,
    Follow,
    Genre,
    Notification,
    Novel,
    Rating,
    Tag,
    User,
)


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
    list_display = ("id", "title", "display_novel", "num", "is_draft", "publish_at")
    list_filter = ("is_draft",)
    list_select_related = ("novel",)  # display_novel reads the novel on every row
    search_fields = ("title",)


class BookmarkAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "novel", "chapter")
    list_select_related = ("user", "novel", "chapter")


admin.site.register(User, UserAdmin)
admin.site.register(Novel, NovelAdmin)
admin.site.register(Chapter, ChapterAdmin)
admin.site.register(Bookmark, BookmarkAdmin)
admin.site.register(Genre)
admin.site.register(Comment)
admin.site.register(Tag)
admin.site.register(Rating)
admin.site.register(Follow)
admin.site.register(Notification)
