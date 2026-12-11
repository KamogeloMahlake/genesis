"""Creating "new chapter" notifications."""

from novel.models import Bookmark, Chapter, Follow, Notification


def notify_if_due(chapter):
    """Notify followers and bookmarkers once, when a chapter first becomes readable.

    Safe to call repeatedly (every save, plus the scheduled-publish command): the
    ``notified`` flag is claimed with one UPDATE, so two callers racing cannot both
    send. Returns the number of notifications created.
    """
    if not chapter.is_visible():
        return 0
    claimed = Chapter.objects.filter(pk=chapter.pk, notified=False).update(
        notified=True
    )
    if not claimed:
        return 0

    novel = chapter.novel
    recipients = set()
    if novel.user_id:
        recipients |= set(
            Follow.objects.filter(author_id=novel.user_id).values_list(
                "user_id", flat=True
            )
        )
    # A bookmark with no chapter means "saved"; one with a chapter is reading progress.
    recipients |= set(
        Bookmark.objects.filter(novel=novel, chapter__isnull=True).values_list(
            "user_id", flat=True
        )
    )
    recipients.discard(novel.user_id)  # never notify the author about their own chapter

    Notification.objects.bulk_create(
        [
            Notification(user_id=user_id, novel=novel, chapter=chapter)
            for user_id in recipients
        ]
    )
    return len(recipients)
