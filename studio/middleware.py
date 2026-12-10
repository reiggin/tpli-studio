import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect


class SessionTimeoutMiddleware:
    """Sign people out after a hard limit, however busy they are. The idle limit is SESSION_COOKIE_AGE,
    which renews on every request. With Cloudflare Access sign-in, Cloudflare's session sets the limit."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and not getattr(request, "sso_email", None):
            started = request.session.get("session_started")
            if started is None:
                request.session["session_started"] = started = time.time()
            if time.time() - started > settings.STUDIO_SESSION_MAX_SECONDS:
                logout(request)
                messages.info(request, "You were signed out for safety. Please sign in again.")
                return redirect("login")
        return self.get_response(request)
