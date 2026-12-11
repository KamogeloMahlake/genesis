"""Small fixed-window rate limiter on top of Django's cache (no extra package).

``hit(cache, key, limit, window)`` counts one request and says whether it is allowed.
The ``rate_limited`` decorator applies it to a view, keyed by client address.
It uses ``cache.add`` then ``cache.incr``, which are atomic in Redis and in
Django's local-memory cache, so concurrent requests cannot slip past the limit.
"""

import functools


def hit(cache, key, limit, window):
    """Count one request. Returns (allowed, remaining)."""
    # add() only succeeds for the first request in a window and starts its timer.
    if cache.add(key, 1, timeout=window):
        return True, limit - 1
    try:
        count = cache.incr(key)
    except ValueError:  # the key expired between add() and incr()
        cache.add(key, 1, timeout=window)
        count = 1
    return count <= limit, max(0, limit - count)


def client_ip(request, trust_proxy=False):
    """The caller's address. Only trust X-Forwarded-For if a proxy you control sets it."""
    if trust_proxy:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip() or "unknown"
    return request.META.get("REMOTE_ADDR") or "unknown"


def rate_limited(scope, limit, window, methods=("POST",), json=False):
    """Decorator: at most ``limit`` calls per ``window`` seconds per client for ``methods``.

    Over the limit the view is skipped and the client gets HTTP 429 with a Retry-After
    header (a JSON body when ``json`` is true, plain text otherwise).
    """

    def decorator(view):
        @functools.wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method in methods:
                # Imported here so this module can be tested without Django settings.
                from django.conf import settings
                from django.core.cache import cache
                from django.http import HttpResponse, JsonResponse

                if not getattr(settings, "RATELIMIT_ENABLED", True):
                    return view(request, *args, **kwargs)
                ip = client_ip(
                    request, getattr(settings, "RATELIMIT_TRUST_PROXY", False)
                )
                allowed, _ = hit(cache, f"rl:{scope}:{ip}", limit, window)
                if not allowed:
                    if json:
                        response = JsonResponse(
                            {"error": "Too many requests. Please slow down."},
                            status=429,
                        )
                    else:
                        response = HttpResponse(
                            "Too many requests. Please wait a moment and try again.",
                            status=429,
                            content_type="text/plain",
                        )
                    response["Retry-After"] = str(window)
                    return response
            return view(request, *args, **kwargs)

        return wrapper

    return decorator
