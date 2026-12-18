import posixpath
from urllib.parse import unquote, urlparse

from django.http import HttpRequest
from django.urls import reverse

from django_github_sso import conf


def normalize_redirect_path(path: str) -> str:
    """Return a normalized local redirect path or an empty string if unsafe.

    Removes dot segments and URL-encoded characters, rejects protocol-relative
    paths, backslashes and control characters.
    """
    if not path:
        return ""
    decoded = unquote(path).replace("\\", "/")
    if not decoded.startswith("/") or decoded.startswith("//"):
        return ""
    if any(ord(char) < 32 or ord(char) == 127 for char in decoded):
        return ""
    if any(char in decoded for char in ("?", "#")):
        return ""
    normalized = posixpath.normpath(decoded)
    if normalized in ("", "."):
        normalized = "/"
    if normalized.startswith("//"):
        normalized = "/" + normalized.lstrip("/")
    if decoded.endswith("/") and normalized != "/":
        normalized += "/"
    return normalized


def get_next_path(next_param: str) -> str:
    """Extract a normalized local path from the `next` parameter."""
    if not next_param:
        return ""
    clean_param = (
        next_param
        if next_param.startswith("http") or next_param.startswith("/")
        else f"//{next_param}"
    )
    return normalize_redirect_path(urlparse(clean_param).path)


def get_admin_route_path(request: HttpRequest) -> str:
    """Return the normalized admin route path for the current request."""
    admin_route = getattr(conf, "SSO_ADMIN_ROUTE", "admin:index")
    if callable(admin_route):
        admin_route = admin_route(request)
    route_path = reverse(admin_route)
    return normalize_redirect_path(route_path) or route_path


def is_admin_path(request: HttpRequest) -> bool:
    """Check if the request path is for the admin interface.

    This function checks if the current request path starts with the admin route
    defined in the settings. It also checks the 'next' parameter in the GET request
    and the 'sso_next_url' in the session to determine if the next destination is
    the admin interface.

    """
    admin_route = get_admin_route_path(request)
    candidates = (
        normalize_redirect_path(request.path),
        get_next_path(request.GET.get("next", "")),
        normalize_redirect_path(request.session.get("sso_next_url", "")),
    )
    return any(path and path.startswith(admin_route) for path in candidates)


def is_page_path(request: HttpRequest) -> bool:
    return not is_admin_path(request)
