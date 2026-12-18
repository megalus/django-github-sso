import pytest
from django.contrib.sites.models import Site

from django_github_sso import conf
from django_github_sso.main import GithubAuth

pytestmark = pytest.mark.django_db


def test_scopes(callback_request):
    # Arrange
    gt = GithubAuth(callback_request)

    # Assert
    assert gt.scopes == conf.GITHUB_SSO_SCOPES


def test_get_redirect_uri_with_http(callback_request, monkeypatch):
    # Arrange
    expected_scheme = "http"
    monkeypatch.setattr(conf, "GITHUB_SSO_CALLBACK_DOMAIN", None)
    current_site_domain = Site.objects.get_current().domain

    # Act
    github = GithubAuth(callback_request)

    # Assert
    assert (
        github.get_redirect_uri()
        == f"{expected_scheme}://{current_site_domain}/github_sso/callback/"
    )


def test_get_redirect_uri_with_reverse_proxy(
    callback_request_from_reverse_proxy, monkeypatch
):
    # Arrange
    expected_scheme = "https"
    monkeypatch.setattr(conf, "GITHUB_SSO_CALLBACK_DOMAIN", None)
    current_site_domain = Site.objects.get_current().domain

    # Act
    github = GithubAuth(callback_request_from_reverse_proxy)

    # Assert
    assert (
        github.get_redirect_uri()
        == f"{expected_scheme}://{current_site_domain}/github_sso/callback/"
    )


def test_redirect_uri_with_custom_domain(callback_request_from_reverse_proxy, monkeypatch):
    # Arrange
    monkeypatch.setattr(conf, "GITHUB_SSO_CALLBACK_DOMAIN", "my-other-domain.com")

    # Act
    github = GithubAuth(callback_request_from_reverse_proxy)

    # Assert
    assert github.get_redirect_uri() == "https://my-other-domain.com/github_sso/callback/"


def test_get_redirect_uri_from_multiple_reverse_proxies(rf, query_string, monkeypatch):
    # Arrange
    expected_scheme = "https"
    monkeypatch.setattr(conf, "GITHUB_SSO_CALLBACK_DOMAIN", None)
    current_site_domain = Site.objects.get_current().domain
    request = rf.get(
        f"/github_sso/callback/?{query_string}", HTTP_X_FORWARDED_PROTO="https, https"
    )

    # Act
    github = GithubAuth(request)

    # Assert
    assert (
        github.get_redirect_uri()
        == f"{expected_scheme}://{current_site_domain}/github_sso/callback/"
    )


@pytest.mark.parametrize(
    "admin_enabled, pages_enabled, next_url, expected",
    [
        (True, False, "/admin/", True),
        (True, False, "/secret/", False),
        (True, False, "/admin/../secret/", False),
        (True, False, "/admin/%2e%2e/secret/", False),
        (False, True, "/secret/", True),
        (False, True, "/admin/", False),
        (False, True, "/secret/../admin/", False),
        (False, True, "/secret/%2e%2e/admin/", False),
    ],
)
def test_check_enabled_uses_normalized_path(
    callback_request,
    settings,
    admin_enabled,
    pages_enabled,
    next_url,
    expected,
):
    # Arrange
    settings.GITHUB_SSO_ENABLED = True
    settings.GITHUB_SSO_ADMIN_ENABLED = admin_enabled
    settings.GITHUB_SSO_PAGES_ENABLED = pages_enabled
    github = GithubAuth(callback_request)

    # Act
    result, _ = github.check_enabled(next_url)

    # Assert
    assert result is expected


def test_check_enabled_rejects_unsafe_next(callback_request, settings):
    # Arrange
    settings.GITHUB_SSO_ENABLED = True
    settings.GITHUB_SSO_ADMIN_ENABLED = None
    settings.GITHUB_SSO_PAGES_ENABLED = None
    github = GithubAuth(callback_request)

    # Act
    result, message = github.check_enabled("//evil.example/secret/")

    # Assert
    assert result is False
    assert message == "Invalid redirect URL."
