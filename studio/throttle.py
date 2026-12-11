"""Slow down password guessing and form spam.

Cloudflare Access is the first lock. This is the second one. Counts live in the app's cache,
so a restart clears them. That is fine for a small firm.
"""
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.dispatch import receiver
from django.utils import timezone

WINDOW = 15 * 60
MAX_PER_USERNAME = 5
MAX_PER_IP = 30


def client_ip(request):
    # Only the Cloudflare tunnel can reach the app, so its header is trusted.
    return (request.META.get("HTTP_CF_CONNECTING_IP") or request.META.get("REMOTE_ADDR") or "")[:64]


def _bump(key, window):
    if cache.add(key, 1, window):
        return 1
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, window)
        return 1


def allow(request, name, limit, window):
    """True while this address has used this action fewer than `limit` times in `window` seconds."""
    return _bump(f"throttle:{name}:{client_ip(request)}", window) <= limit


def is_locked(request, username):
    u = (username or "").strip().lower()
    if u and (cache.get(f"login:user:{u}") or 0) >= MAX_PER_USERNAME:
        return True
    return (cache.get(f"login:ip:{client_ip(request)}") or 0) >= MAX_PER_IP


@receiver(user_login_failed)
def record_failure(sender, credentials, request=None, **kwargs):
    if request is None:
        return
    _bump(f"login:user:{str(credentials.get('username', '')).strip().lower()[:150]}", WINDOW)
    _bump(f"login:ip:{client_ip(request)}", WINDOW)


@receiver(user_logged_in)
def clear_failures(sender, request, user, **kwargs):
    cache.delete(f"login:user:{user.get_username().lower()}")
    if request is not None and hasattr(request, "session"):
        request.session["session_started"] = timezone.now().timestamp()


class ThrottledLoginView(LoginView):
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        if is_locked(request, request.POST.get("username")):
            form = self.get_form()
            return self.render_to_response(self.get_context_data(form=form, locked=True))
        return super().post(request, *args, **kwargs)
