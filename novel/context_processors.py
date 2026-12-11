from novel.models import Notification


def notifications(request):
    """Unread count for the bell in the header (one small indexed query, logged-in users only)."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    return {
        "unread_notifications": Notification.objects.filter(
            user=user, read=False
        ).count()
    }
