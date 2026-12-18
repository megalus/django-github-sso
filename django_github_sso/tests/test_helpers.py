import pytest

from django_github_sso.helpers import (
    get_next_path,
    is_admin_path,
    normalize_redirect_path,
)


@pytest.mark.parametrize(
    "path, expected",
    [
        ("/secret/", "/secret/"),
        ("/secret", "/secret"),
        ("/", "/"),
        ("/admin/../secret/", "/secret/"),
        ("/admin/%2e%2e/secret/", "/secret/"),
        ("/admin%2f..%2fsecret/", "/secret/"),
        ("/secret/../admin/", "/admin/"),
        ("/a/../../secret/", "/secret/"),
        ("//evil.example/secret/", ""),
        ("////evil.example/secret/", ""),
        ("/\\evil.example/secret/", ""),
        ("/%5Cevil.example/secret/", ""),
        ("https://evil.example/secret/", ""),
        ("secret/", ""),
        ("/secret/\n", ""),
    ],
)
def test_normalize_redirect_path(path, expected):
    assert normalize_redirect_path(path) == expected


@pytest.mark.parametrize(
    "next_param, expected",
    [
        ("/secret/", "/secret/"),
        ("/admin/../secret/", "/secret/"),
        ("/admin/%2e%2e/secret/", "/secret/"),
        ("bad-domain.com/secret/", "/secret/"),
        ("https://evil.example/secret/", "/secret/"),
        ("https://evil.example", ""),
        ("////evil.example/secret/", ""),
        ("/\\evil.example/secret/", ""),
        ("", ""),
    ],
)
def test_get_next_path(next_param, expected):
    assert get_next_path(next_param) == expected


def test_is_admin_path_ignores_traversal_in_next(rf):
    request = rf.get("/secret/", {"next": "/admin/../secret/"})
    request.session = {}

    assert is_admin_path(request) is False


def test_is_admin_path_normalizes_next(rf):
    request = rf.get("/secret/", {"next": "/admin/"})
    request.session = {}

    assert is_admin_path(request) is True


def test_is_admin_path_normalizes_session(rf):
    request = rf.get("/secret/")
    request.session = {"sso_next_url": "/secret/../admin/"}

    assert is_admin_path(request) is True


def test_is_admin_path_normalizes_request_path(rf):
    request = rf.get("/admin/../secret/")
    request.session = {}

    assert is_admin_path(request) is False
