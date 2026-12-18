from copy import deepcopy
from unittest.mock import MagicMock

import pytest
from github.Organization import Organization

from django_github_sso.main import UserHelper
from django_github_sso.models import User

pytestmark = pytest.mark.django_db


def test_user_email(github_mock, auth_user_mock, callback_request):
    # Act
    helper = UserHelper(github_mock, auth_user_mock, callback_request)
    helper.email_is_valid()

    # Assert
    assert helper.user_email.email == "peter@dailybugle.info"


@pytest.mark.parametrize(
    "allowable_domains, expected_result", [(["dailyplanet.com"], False), ([], True)]
)
def test_email_is_valid(
    github_mock,
    auth_user_mock,
    callback_request,
    allowable_domains,
    expected_result,
    settings,
):
    # Arrange
    settings.GITHUB_SSO_ALLOWABLE_DOMAINS = allowable_domains

    # Act
    helper = UserHelper(github_mock, auth_user_mock, callback_request)

    # Assert
    assert helper.email_is_valid()[0] == expected_result


@pytest.mark.parametrize(
    "email, allowable_domains, verified, expected_result",
    [
        # A verified outsider must not bypass the allowable domains check.
        ("outsider@gmail.com", ["corp.example"], True, False),
        # Unverified emails must be rejected even inside an allowable domain.
        ("peter@corp.example", ["corp.example"], False, False),
        # Unverified emails outside allowable domains must be rejected.
        ("outsider@gmail.com", ["corp.example"], False, False),
        # Exact domain match is accepted.
        ("peter@corp.example", ["corp.example"], True, True),
        # Domain matching must be case-insensitive.
        ("peter@CORP.EXAMPLE", ["corp.example"], True, True),
        # Look-alike domains must not match by substring.
        ("peter@notcorp.example", ["corp.example"], True, False),
        ("peter@corp.example.evil.com", ["corp.example"], True, False),
        # Wildcard allows any domain but still requires a verified email.
        ("outsider@gmail.com", ["*"], True, True),
        ("outsider@gmail.com", ["*"], False, False),
        # Empty list allows any domain but still requires a verified email.
        ("outsider@gmail.com", [], True, True),
        ("outsider@gmail.com", [], False, False),
    ],
)
def test_email_is_valid_enforces_domains_and_verification(
    email,
    allowable_domains,
    verified,
    expected_result,
    github_mock,
    auth_user_mock,
    email_data_mock,
    callback_request,
    settings,
):
    # Arrange
    settings.GITHUB_SSO_ALLOWABLE_DOMAINS = allowable_domains
    settings.GITHUB_SSO_CHECK_ONLY_PRIMARY_EMAIL = True
    email_data_mock.email = email
    email_data_mock.verified = verified
    helper = UserHelper(github_mock, auth_user_mock, callback_request)

    # Act
    result, _ = helper.email_is_valid()

    # Assert
    assert result is expected_result


def test_email_is_valid_accepts_verified_secondary_email(
    github_mock,
    auth_user_mock,
    email_data_mock,
    callback_request,
    settings,
):
    # Arrange
    settings.GITHUB_SSO_ALLOWABLE_DOMAINS = ["corp.example"]
    settings.GITHUB_SSO_CHECK_ONLY_PRIMARY_EMAIL = False
    secondary_email = deepcopy(email_data_mock)
    secondary_email.primary = False
    secondary_email.email = "peter@corp.example"
    secondary_email.verified = True
    auth_user_mock.get_emails.return_value = [email_data_mock, secondary_email]
    helper = UserHelper(github_mock, auth_user_mock, callback_request)

    # Act
    result, _ = helper.email_is_valid()

    # Assert
    assert result is True
    assert helper.user_email.email == "peter@corp.example"


@pytest.mark.parametrize(
    "email, verified",
    [
        ("peter@notcorp.example", True),
        ("peter@corp.example", False),
        ("outsider@gmail.com", True),
    ],
)
def test_email_is_valid_rejects_invalid_secondary_emails(
    email,
    verified,
    github_mock,
    auth_user_mock,
    email_data_mock,
    callback_request,
    settings,
):
    # Arrange
    settings.GITHUB_SSO_ALLOWABLE_DOMAINS = ["corp.example"]
    settings.GITHUB_SSO_CHECK_ONLY_PRIMARY_EMAIL = False
    secondary_email = deepcopy(email_data_mock)
    secondary_email.primary = False
    secondary_email.email = email
    secondary_email.verified = verified
    auth_user_mock.get_emails.return_value = [email_data_mock, secondary_email]
    helper = UserHelper(github_mock, auth_user_mock, callback_request)

    # Act
    result, _ = helper.email_is_valid()

    # Assert
    assert result is False


@pytest.mark.parametrize("auto_create_super_user", [True, False])
def test_get_or_create_user(
    auto_create_super_user, callback_request, settings, github_mock, auth_user_mock
):
    # Arrange
    settings.GITHUB_SSO_AUTO_CREATE_FIRST_SUPERUSER = auto_create_super_user

    # Act
    helper = UserHelper(github_mock, auth_user_mock, callback_request)
    user = helper.get_or_create_user()

    # Assert
    assert user.first_name == helper.first_name
    assert user.last_name == helper.family_name
    assert user.username == auth_user_mock.login
    assert user.email == helper.user_email.email
    assert user.is_active is True
    assert user.is_staff == auto_create_super_user
    assert user.is_superuser == auto_create_super_user


@pytest.mark.parametrize("auto_create_super_user", [True, False])
def test_get_or_create_user_with_no_name(
    auto_create_super_user,
    callback_request,
    settings,
    github_mock,
    auth_user_mock_no_name,
):
    # Arrange
    settings.GITHUB_SSO_AUTO_CREATE_FIRST_SUPERUSER = auto_create_super_user

    # Act
    helper = UserHelper(github_mock, auth_user_mock_no_name, callback_request)
    user = helper.get_or_create_user()

    # Assert
    assert user.first_name == helper.first_name
    assert user.last_name == helper.family_name
    assert user.username == auth_user_mock_no_name.login
    assert user.email == helper.user_email.email
    assert user.is_active is True
    assert user.is_staff == auto_create_super_user
    assert user.is_superuser == auto_create_super_user


@pytest.mark.parametrize(
    "always_update_user_data, expected_is_equal", [(True, False), (False, True)]
)
def test_update_existing_user_record_for_different_emails(
    always_update_user_data,
    callback_request,
    expected_is_equal,
    github_mock,
    auth_user_mock,
    updated_github_mocks,
    settings,
):
    # Arrange
    User.objects.all().delete()
    settings.GITHUB_SSO_ALWAYS_UPDATE_USER_DATA = always_update_user_data
    settings.GITHUB_SSO_UNIQUE_EMAIL = False

    helper = UserHelper(github_mock, auth_user_mock, callback_request)
    helper.get_or_create_user()
    user = helper.get_or_create_user()
    original_first_name = user.first_name
    original_last_name = user.last_name
    original_email = user.email

    # Act
    updated_user_helper = UserHelper(*updated_github_mocks, callback_request)
    user = updated_user_helper.get_or_create_user()

    # Assert
    assert (original_first_name == user.first_name) == expected_is_equal
    assert (original_last_name == user.last_name) == expected_is_equal
    assert (original_email == user.email) == expected_is_equal


def test_add_all_users_to_staff_list(
    faker, github_mock, auth_user_mock, email_data_mock, callback_request, settings
):
    # Arrange
    settings.GITHUB_SSO_STAFF_LIST = ["*"]
    settings.GITHUB_SSO_AUTO_CREATE_FIRST_SUPERUSER = False
    settings.GITHUB_SSO_CALLBACK_DOMAIN = "localhost:8000"

    emails = [
        faker.email(),
        faker.email(),
        faker.email(),
    ]

    # Act
    for email in emails:
        mock = deepcopy(github_mock)
        a_mock = deepcopy(auth_user_mock)
        e_mock = deepcopy(email_data_mock)
        e_mock.email = email
        a_mock.get_emails.return_value = [e_mock]
        a_mock.id = faker.random_int()
        a_mock.name = faker.name()
        a_mock.login = faker.user_name()
        mock.get_user.return_value = a_mock
        helper = UserHelper(mock, a_mock, callback_request)
        helper.get_or_create_user()
        helper.find_user()

    # Assert
    assert User.objects.filter(is_staff=True).count() == 3


def test_create_staff_from_list(
    github_mock, auth_user_mock, callback_request, settings, email_data_mock
):
    # Arrange
    settings.GITHUB_SSO_AUTO_CREATE_FIRST_SUPERUSER = False
    settings.GITHUB_SSO_STAFF_LIST = [email_data_mock.email]
    settings.GITHUB_SSO_CALLBACK_DOMAIN = "localhost:8000"
    User.objects.all().delete()

    # Act
    helper = UserHelper(github_mock, auth_user_mock, callback_request)
    user = helper.get_or_create_user()

    # Assert
    assert user.is_active is True
    assert user.is_staff is True
    assert user.is_superuser is False


def test_create_super_user_from_list(
    github_mock, auth_user_mock, callback_request, settings, email_data_mock
):
    # Arrange
    settings.GITHUB_SSO_AUTO_CREATE_FIRST_SUPERUSER = False
    settings.GITHUB_SSO_SUPERUSER_LIST = [email_data_mock.email]
    settings.GITHUB_SSO_CALLBACK_DOMAIN = "localhost:8000"
    User.objects.all().delete()

    # Act
    helper = UserHelper(github_mock, auth_user_mock, callback_request)
    user = helper.get_or_create_user()

    # Assert
    assert user.is_active is True
    assert user.is_staff is True
    assert user.is_superuser is True


def test_pre_create_user_return_full_args(
    callback_request, settings, github_mock, auth_user_mock
):
    # Arrange
    settings.GITHUB_SSO_PRE_CREATE_USER_RETURN_FULL_ARGS = True
    extra_args = {
        "username__iexact": "spiderman",
        "defaults": {
            "email": "peter@dailybugle.info",
            "is_active": True,
        },
    }

    # Act
    helper = UserHelper(github_mock, auth_user_mock, callback_request)
    user = helper.get_or_create_user(extra_args)

    # Assert
    assert user is not None
    assert User.objects.count() == 1


def test_duplicated_emails(github_mock, auth_user_mock, callback_request):
    # Arrange
    helper = UserHelper(github_mock, auth_user_mock, callback_request)
    user = helper.get_or_create_user()
    user.email = user.email.upper()
    user.username = user.username.upper()
    user.save()

    # Act
    same_user_helper = UserHelper(github_mock, auth_user_mock, callback_request)
    same_user_helper.get_or_create_user()
    same_user = same_user_helper.find_user()

    # Assert
    assert user.id == same_user.id
    assert User.objects.count() == 1


def test_username_collision_does_not_link_existing_user(
    github_mock,
    auth_user_mock,
    email_data_mock,
    callback_request,
    settings,
):
    # Arrange
    victim = User.objects.create(
        username="victim",
        email="victim@corp.example",
        is_active=True,
        is_staff=True,
        is_superuser=True,
    )
    settings.GITHUB_SSO_ALLOWABLE_DOMAINS = ["gmail.com"]
    settings.GITHUB_SSO_UNIQUE_EMAIL = False
    settings.GITHUB_SSO_AUTO_CREATE_FIRST_SUPERUSER = False
    auth_user_mock.login = "victim"
    email_data_mock.email = "attacker@gmail.com"
    email_data_mock.verified = True
    helper = UserHelper(github_mock, auth_user_mock, callback_request)

    # Act
    user = helper.get_or_create_user()

    # Assert
    assert user.id != victim.id
    assert user.username == "victim-2"
    assert user.is_staff is False
    assert user.is_superuser is False
    victim.refresh_from_db()
    assert victim.is_staff is True
    assert victim.is_superuser is True
    assert User.objects.count() == 2


def test_find_user_does_not_link_by_username_only(
    github_mock,
    auth_user_mock,
    email_data_mock,
    callback_request,
    settings,
):
    # Arrange
    User.objects.create(
        username="victim",
        email="victim@corp.example",
        is_active=True,
        is_staff=True,
        is_superuser=True,
    )
    settings.GITHUB_SSO_UNIQUE_EMAIL = False
    auth_user_mock.login = "victim"
    email_data_mock.email = "attacker@gmail.com"
    email_data_mock.verified = True
    helper = UserHelper(github_mock, auth_user_mock, callback_request)
    helper.email_is_valid()

    # Act
    user = helper.find_user()

    # Assert
    assert user is None


def test_existing_user_linked_by_username_and_verified_email(
    github_mock,
    auth_user_mock,
    email_data_mock,
    callback_request,
    settings,
):
    # Arrange
    existing_user = User.objects.create(
        username="victim",
        email="peter@dailybugle.info",
        is_active=True,
    )
    settings.GITHUB_SSO_UNIQUE_EMAIL = False
    settings.GITHUB_SSO_ALWAYS_UPDATE_USER_DATA = False
    settings.GITHUB_SSO_AUTO_CREATE_FIRST_SUPERUSER = False
    auth_user_mock.login = "victim"
    email_data_mock.email = "peter@dailybugle.info"
    email_data_mock.verified = True
    helper = UserHelper(github_mock, auth_user_mock, callback_request)

    # Act
    user = helper.get_or_create_user()

    # Assert
    assert user.id == existing_user.id
    assert User.objects.count() == 1


def test_linked_user_is_matched_by_github_id(
    github_mock,
    auth_user_mock,
    email_data_mock,
    callback_request,
    settings,
):
    # Arrange
    settings.GITHUB_SSO_UNIQUE_EMAIL = False
    settings.GITHUB_SSO_ALWAYS_UPDATE_USER_DATA = False
    helper = UserHelper(github_mock, auth_user_mock, callback_request)
    original_user = helper.get_or_create_user()
    renamed_user = deepcopy(auth_user_mock)
    renamed_user.login = "renamed-user"
    renamed_user.name = "Renamed User"
    renamed_email = deepcopy(email_data_mock)
    renamed_email.primary = True
    renamed_email.email = "renamed@other.example"
    renamed_email.verified = True
    renamed_user.get_emails.return_value = [renamed_email]
    renamed_helper = UserHelper(github_mock, renamed_user, callback_request)

    # Act
    user = renamed_helper.find_user()

    # Assert
    assert user is not None
    assert user.id == original_user.id


def test_reused_github_username_does_not_link_existing_user(
    github_mock,
    auth_user_mock,
    email_data_mock,
    callback_request,
    settings,
):
    # Arrange
    settings.GITHUB_SSO_UNIQUE_EMAIL = False
    settings.GITHUB_SSO_ALWAYS_UPDATE_USER_DATA = False
    helper = UserHelper(github_mock, auth_user_mock, callback_request)
    original_user = helper.get_or_create_user()
    attacker = deepcopy(auth_user_mock)
    attacker.id = 99999
    attacker.login = "spiderman"
    attacker_email = deepcopy(email_data_mock)
    attacker_email.primary = True
    attacker_email.email = "attacker@gmail.com"
    attacker_email.verified = True
    attacker.get_emails.return_value = [attacker_email]
    attacker_helper = UserHelper(github_mock, attacker, callback_request)
    attacker_helper.email_is_valid()

    # Act
    found_user = attacker_helper.find_user()
    attacker_user = attacker_helper.get_or_create_user()

    # Assert
    assert found_user is None
    assert attacker_user.id != original_user.id
    assert User.objects.count() == 2


@pytest.mark.parametrize(
    "allowable_orgs, member_orgs, expected",
    [
        (["org1"], ["org1"], True),
        (["org1", "org2"], ["org1"], False),
        (["org1", "org2"], ["org1", "org2"], True),
    ],
)
def test_user_is_valid_requires_all_allowable_orgs(
    allowable_orgs,
    member_orgs,
    expected,
    github_mock,
    auth_user_mock,
    member_data_mock,
    callback_request,
    settings,
):
    # Arrange
    orgs = []
    for org_name in member_orgs:
        org = MagicMock(Organization)
        org.name = org_name
        org.get_members.return_value = [member_data_mock]
        orgs.append(org)
    auth_user_mock.get_orgs.return_value = orgs
    settings.GITHUB_SSO_ALLOWABLE_ORGS = allowable_orgs
    settings.GITHUB_SSO_NEEDED_REPOS = []
    settings.GITHUB_SSO_ACCEPT_OUTSIDE_COLLABORATORS = False
    helper = UserHelper(github_mock, auth_user_mock, callback_request)

    # Act
    result, _ = helper.user_is_valid()

    # Assert
    assert result is expected
