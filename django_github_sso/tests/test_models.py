import pytest
from django.contrib.auth.models import User

from django_github_sso.main import UserHelper
from django_github_sso.models import GitHubSSOUser

pytestmark = pytest.mark.django_db(transaction=True)


def test_github_sso_model(github_mock, auth_user_mock, callback_request):
    # Act
    helper = UserHelper(github_mock, auth_user_mock, callback_request)
    user = helper.get_or_create_user()

    # Assert
    assert user.githubssouser.github_id == auth_user_mock.id
    assert user.githubssouser.picture_url == auth_user_mock.avatar_url
    assert user.githubssouser.user_name == auth_user_mock.login


def test_user_with_custom_field_names(
    custom_user_model,
    github_mock,
    auth_user_mock,
    callback_request,
):
    # Arrange
    from django_github_sso.main import UserHelper

    # Act
    helper = UserHelper(github_mock, auth_user_mock, callback_request)
    user = helper.get_or_create_user()

    # Assert
    assert user.user_name == "spiderman"
    assert user.mail == "peter@dailybugle.info"


def test_picture_escapes_url():
    # Arrange
    sso_user = GitHubSSOUser(
        user=User(username="spiderman"),
        picture_url='x" onerror="alert(1)',
    )

    # Act
    html = sso_user.picture

    # Assert
    assert 'onerror="alert(1)"' not in html
    assert "&quot; onerror=&quot;alert(1)" in html
