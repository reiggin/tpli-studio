"""Sign in through Cloudflare Access.

Cloudflare Access already checked who the person is. It adds a signed token to each request.
This code checks the token's signature, its audience, its issuer, and its expiry. Then it signs
in the portal user whose email matches. Nobody needs a second password.

Turn it on with two settings in .env:
  CF_ACCESS_TEAM_DOMAIN=yourteam.cloudflareaccess.com
  CF_ACCESS_AUD=<AUD tag of the TPLI Studio app>
With either one missing, this code does nothing and the normal password page works.
"""
import logging
import threading

import jwt
from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.http import HttpResponse
from django.shortcuts import render

log = logging.getLogger(__name__)
HEADER = "HTTP_CF_ACCESS_JWT_ASSERTION"
SESSION_EMAIL_KEY = "sso_email"
SKIP_PREFIXES = ("/hooks/", "/static/", "/logout/", "/intake/", "/cal/")

_client_lock = threading.Lock()
_clients = {}


def enabled():
    return bool(settings.CF_ACCESS_TEAM_DOMAIN and settings.CF_ACCESS_AUDS)


def _signing_key(token):
    """Fetch Cloudflare's public key for this token. The client caches the keys."""
    url = f"https://{settings.CF_ACCESS_TEAM_DOMAIN}/cdn-cgi/access/certs"
    with _client_lock:
        client = _clients.get(url)
        if client is None:
            client = _clients[url] = jwt.PyJWKClient(url, cache_keys=True, lifespan=3600, timeout=5)
    return client.get_signing_key_from_jwt(token).key


def verified_email(request):
    """The email in a valid Access token, or None."""
    token = request.META.get(HEADER, "")
    if not token or not enabled():
        return None
    try:
        claims = jwt.decode(
            token, _signing_key(token), algorithms=["RS256"],
            audience=settings.CF_ACCESS_AUDS, issuer=f"https://{settings.CF_ACCESS_TEAM_DOMAIN}",
            options={"require": ["exp", "iss", "aud"]},
        )
    except Exception as exc:  # bad signature, wrong app, expired, or keys not reachable
        log.warning("Access token rejected: %s", exc.__class__.__name__)
        return None
    email = (claims.get("email") or "").strip().lower()
    return email or None


def user_for_email(email):
    """The one active portal user for this email, or None."""
    User = get_user_model()
    users = list(User.objects.filter(email__iexact=email, is_active=True)[:2])
    return users[0] if len(users) == 1 else None  # none, or two share the email: do not guess


class CloudflareAccessMiddleware:
    """Place after AuthenticationMiddleware."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.sso_email = None
        if enabled() and not request.path.startswith(SKIP_PREFIXES):
            email = verified_email(request)
            if email:
                request.sso_email = email
                current = request.user if request.user.is_authenticated else None
                if current is None or request.session.get(SESSION_EMAIL_KEY) != email:
                    user = user_for_email(email)
                    if user is None:
                        if current is not None:
                            logout(request)
                        return render(request, "registration/sso_no_account.html", {"email": email}, status=403)
                    if current is not None:
                        logout(request)  # a different person on this browser
                    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
                    request.session[SESSION_EMAIL_KEY] = email
        return self.get_response(request)
