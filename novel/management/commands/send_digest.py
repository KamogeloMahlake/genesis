from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.urls import reverse

from novel.models import Notification, User


class Command(BaseCommand):
    help = "Email each user a digest of their unread, not-yet-emailed new-chapter notifications. Run daily (cron)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Print what would be sent without sending.",
        )

    def handle(self, *args, **options):
        base = getattr(settings, "SITE_URL", "").rstrip("/")
        pending = Notification.objects.filter(read=False, emailed=False).exclude(
            user__email=""
        )
        user_ids = list(pending.values_list("user_id", flat=True).distinct())
        sent = 0
        for user in User.objects.filter(pk__in=user_ids):
            items = list(
                pending.filter(user=user).select_related("novel", "chapter")[:50]
            )
            lines = [
                f"- {n.novel.title}: {n.chapter.title}\n  {base}{reverse('chapter', args=[n.chapter_id])}"
                for n in items
            ]
            body = (
                f"Hi {user.username},\n\nNew chapters since your last visit:\n\n"
                + "\n".join(lines)
                + f"\n\nSee them all: {base}{reverse('notifications')}\n"
            )
            if options["dry_run"]:
                self.stdout.write(f"--- to {user.email}\n{body}")
            else:
                send_mail("New chapters on Genesis", body, None, [user.email])
                Notification.objects.filter(pk__in=[n.pk for n in items]).update(
                    emailed=True
                )
            sent += 1
        self.stdout.write(
            f"{sent} digest(s) {'previewed' if options['dry_run'] else 'sent'}."
        )
