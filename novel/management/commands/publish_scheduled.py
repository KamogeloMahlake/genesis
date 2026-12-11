from django.core.cache import cache
from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from novel.models import Chapter
from novel.notify import notify_if_due


class Command(BaseCommand):
    help = "Send notifications for scheduled chapters whose publish time has arrived. Run every few minutes (cron)."

    def handle(self, *args, **options):
        due = (
            Chapter.objects.select_related("novel")
            .filter(notified=False, is_draft=False)
            .filter(Q(publish_at__isnull=True) | Q(publish_at__lte=timezone.now()))
        )
        sent = published = 0
        for chapter in due:
            published += 1
            sent += notify_if_due(chapter)
        if published:
            cache.delete("home")  # the home page lists newly visible chapters
        self.stdout.write(
            f"{published} chapter(s) released, {sent} notification(s) created."
        )
