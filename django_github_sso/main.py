from dataclasses import dataclass
from typing import Any, List, Type

import httpx
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.models import User
from django.contrib.sites.shortcuts import get_current_site
from django.db.models import Field
from django.http import HttpRequest
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from github import AuthenticatedUser, Github, Organization, Repository
from github.AuthenticatedUser import EmailData
from loguru import logger
from requests_oauthlib import OAuth2Session

from django_github_sso import conf
from django_github_sso.helpers import normalize_redirect_path
from django_github_sso.models import GitHubSSOUser


@dataclass
class GithubAuth:
    request: HttpRequest

    def get_sso_value(self, key: str) -> Any:
        """
        Get SSO value from configuration, handling callable values.

        If the configuration value is a callable, it will be called with the request.
        Otherwise, the value will be returned as is.

        def get_client_id(request):
            client_ids = {
                "example.com": "your-client-id",
                "other.com": "your-other-client-id",
            }
            return client_ids.get(request.site.domain, None)

        GITHUB_SSO_CLIENT_ID = get_client_id

        Args:
            key: The configuration key without the GITHUB_SSO_ prefix

        Returns:
            The configuration value

        Raises:
            ValueError: If the configuration key is not found
        """
        github_sso_conf = f"GITHUB_SSO_{key.upper()}"
        if hasattr(conf, github_sso_conf):
            value = getattr(conf, github_sso_conf)
            if callable(value):
                logger.debug(
                    f"Value from conf {github_sso_conf} is a callable. Calling it."
                )
                return value(self.request)
            return value
        raise ValueError(f"SSO Configuration '{github_sso_conf}' not found in settings.")

    @property
    def scopes(self) -> list[str]:
        return self.get_sso_value("scopes")

    def get_netloc(self):
        callback_domain = self.get_sso_value("callback_domain")
        if callback_domain:
            logger.debug("Find Netloc using GITHUB_SSO_CALLBACK_DOMAIN")
            return callback_domain

        site = get_current_site(self.request)
        logger.debug("Find Netloc using Site domain")
        return site.domain

    def get_redirect_uri(self) -> str:
        if "HTTP_X_FORWARDED_PROTO" in self.request.META:
            raw_scheme = self.request.META["HTTP_X_FORWARDED_PROTO"]
            # Some reverse proxies may send a comma-separated list like "https,https".
            # Always use the first value and strip whitespace to build a valid URI.
            scheme = raw_scheme.split(",")[0].strip() if raw_scheme else self.request.scheme
        else:
            scheme = self.request.scheme
        netloc = self.get_netloc()
        path = reverse("django_github_sso:oauth_callback")
        callback_uri = f"{scheme}://{netloc}{path}"
        logger.debug(f"Callback URI: {callback_uri}")
        return callback_uri

    def get_auth_info(self) -> tuple[str, str]:
        github = OAuth2Session(
            self.get_sso_value("client_id"),
            redirect_uri=self.get_redirect_uri(),
            scope=self.scopes,
        )
        authorization_url, state = github.authorization_url(
            "https://github.com/login/oauth/authorize"
        )

        return authorization_url, state

    def get_user_token(self, code, state):
        data = {
            "client_id": self.get_sso_value("client_id"),
            "client_secret": self.get_sso_value("client_secret"),
            "code": code,
            "redirect_uri": self.get_redirect_uri(),
            "state": state,
        }
        headers = {"Accept": "application/json"}
        response = httpx.post(
            "https://github.com/login/oauth/access_token",
            data=data,
            headers=headers,
            timeout=self.get_sso_value("token_timeout"),
        )
        return response.json()

    def check_enabled(self, next_url: str) -> tuple[bool, str]:
        response = True, ""
        if not conf.GITHUB_SSO_ENABLED:
            response = False, "GitHub SSO not enabled."
        else:
            normalized_next_url = normalize_redirect_path(next_url)
            if not normalized_next_url:
                response = False, "Invalid redirect URL."
            else:
                admin_route = conf.SSO_ADMIN_ROUTE
                if callable(admin_route):
                    admin_route = admin_route(self.request)
                admin_route_path = reverse(admin_route)
                admin_prefix = normalize_redirect_path(admin_route_path) or admin_route_path
                is_admin_next = normalized_next_url.startswith(admin_prefix)

                admin_enabled = self.get_sso_value("admin_enabled")
                if admin_enabled is False and is_admin_next:
                    response = False, "GitHub SSO not enabled for Admin."

                pages_enabled = self.get_sso_value("pages_enabled")
                if pages_enabled is False and not is_admin_next:
                    response = False, "GitHub SSO not enabled for Pages."

        if response[1]:
            logger.debug(f"SSO Enable Check failed: {response[1]}")

        return response


@dataclass
class UserHelper:
    github: Github
    user: AuthenticatedUser
    request: Any
    user_email: EmailData | None = None
    user_changed: bool = False

    @property
    def first_name(self) -> str:
        return self.get_user_name().split(" ")[0]

    @property
    def family_name(self) -> str:
        return " ".join(self.get_user_name().split(" ")[1:])

    def get_user_emails(self) -> List[EmailData]:
        return self.user.get_emails()

    def get_user_orgs(self) -> List[Organization]:
        return self.user.get_orgs()

    def get_user_repos(self) -> List[Repository]:
        return self.user.get_repos()

    def get_user_name(self) -> str:
        return self.user.name or ""

    def get_user_id(self) -> int:
        return self.user.id

    def get_user_avatar_url(self) -> str:
        return self.user.avatar_url

    def get_user_login(self) -> str:
        return self.user.login

    def get_user_email(self) -> str:
        return self.user_email.email

    @property
    def user_model(self) -> Type[User]:
        return get_user_model()

    @property
    def email_field_name(self) -> str:
        return self.user_model.get_email_field_name()

    @property
    def username_field(self) -> Field:
        return self.user_model._meta.get_field(self.user_model.USERNAME_FIELD)

    def get_linked_user(self) -> User | None:
        github_id = str(self.get_user_id())
        return self.user_model.objects.filter(githubssouser__github_id=github_id).first()

    def get_user_by_verified_email(self) -> User | None:
        query = self.user_model.objects.filter(
            **{f"{self.email_field_name}__iexact": self.get_user_email()}
        )
        return query.get() if query.exists() else None

    def get_user_by_username_and_email(self, username: str) -> User | None:
        query = self.user_model.objects.filter(
            **{
                f"{self.username_field.attname}__iexact": username,
                f"{self.email_field_name}__iexact": self.get_user_email(),
            }
        )
        return query.get() if query.exists() else None

    def get_available_username(self, username: str) -> str:
        candidate = username
        suffix = 1
        max_length = getattr(self.username_field, "max_length", None)
        while self.user_model.objects.filter(
            **{f"{self.username_field.attname}__iexact": candidate}
        ).exists():
            suffix += 1
            suffix_str = f"-{suffix}"
            base = (
                username[: max(0, max_length - len(suffix_str))] if max_length else username
            )
            candidate = f"{base}{suffix_str}"
        return candidate

    def email_is_valid(self) -> tuple[bool, str]:
        auth = GithubAuth(self.request)
        message = ""
        user_email_info = self.get_user_emails()
        user_emails = [data for data in user_email_info if data.primary is True]
        if user_emails:
            self.user_email = user_emails[0]
        else:
            message = "No primary email found."
            logger.warning(message)
            return False, message

        allowable_domains = auth.get_sso_value("allowable_domains")
        normalized_domains = {domain.strip().lower() for domain in allowable_domains}
        allow_any_domain = not normalized_domains or "*" in normalized_domains
        check_only_primary_email = auth.get_sso_value("check_only_primary_email")

        def has_allowed_domain(email: str) -> bool:
            if allow_any_domain:
                return True
            email_domain = email.rsplit("@", 1)[-1].strip().lower()
            return email_domain in normalized_domains

        if check_only_primary_email:
            allowed_email = (
                self.user_email if has_allowed_domain(self.user_email.email) else None
            )
        else:
            allowed_email = next(
                (
                    email
                    for email in user_email_info
                    if email.verified and has_allowed_domain(email.email)
                ),
                None,
            )

        if allowed_email is None:
            message = (
                f"No email found in allowable domains "
                f"(Primary Email: {self.user_email.email})."
            )
            logger.warning(message)
            return False, message

        self.user_email = allowed_email

        if not self.user_email.verified:
            message = f"Email {self.user_email.email} is not verified."
            logger.warning(message)
            return False, message

        return True, message

    def user_is_valid(self) -> tuple[bool, str]:
        auth = GithubAuth(self.request)
        message = ""
        org_found = None
        missing_org = None
        user_orgs = self.get_user_orgs()
        allowable_orgs = auth.get_sso_value("allowable_orgs")
        valid_org = not allowable_orgs
        accept_outside_collaborators = auth.get_sso_value("accept_outside_collaborators")
        for allowable_org in allowable_orgs:
            org_is_valid = False
            for user_org in user_orgs:
                if allowable_org.lower() == user_org.name.lower():
                    org_found = user_org.name
                    if not accept_outside_collaborators:
                        for org_member in user_org.get_members():
                            if org_member.login == self.user.login:
                                org_is_valid = True
                                break
                    else:
                        org_is_valid = True
                    break
            if not org_is_valid:
                missing_org = allowable_org
                valid_org = False
                break
            valid_org = True

        if not valid_org:
            not_member_org = missing_org if org_found else "any allowable orgs"
            message = f"User {self.user.login} is not member in {not_member_org}."
            logger.warning(message)
            return False, message

        needed_repos = auth.get_sso_value("needed_repos")
        valid_repo = not needed_repos
        if not valid_repo:
            user_repos = self.get_user_repos()
            found_repos = []
            for allowable_repo in needed_repos:
                for user_repo in user_repos:
                    if allowable_repo == user_repo.full_name:
                        found_repos.append(user_repo.name)
            if len(found_repos) == len(needed_repos):
                valid_repo = True

        if not valid_repo:
            message = (
                f"User {self.user.login} does not have access to needed "
                f"Repository. Tip: use repository full name (org/name)"
            )
            logger.warning(message)
            return False, message

        return True, message

    def get_or_create_user(self, extra_users_args: dict | None = None):
        auth = GithubAuth(self.request)
        self.email_is_valid()

        use_full_args = auth.get_sso_value("pre_create_user_return_full_args")
        resolved_username = None

        if use_full_args and extra_users_args:
            user, created = self.user_model.objects.get_or_create(**extra_users_args)
        else:
            user_defaults = extra_users_args or {}
            linked_user = self.get_linked_user()

            unique_email = auth.get_sso_value("unique_email")
            if linked_user is not None:
                user = linked_user
                created = False
            elif unique_email:
                if self.username_field.name not in user_defaults:
                    user_defaults[self.username_field.name] = self.get_user_email()
                user, created = self.user_model.objects.get_or_create(
                    **{
                        f"{self.email_field_name}__iexact": self.get_user_email(),
                        "defaults": user_defaults,
                    },
                )
            else:
                username = user_defaults.pop(
                    self.username_field.name, self.get_user_login()
                )
                linked_user = self.get_user_by_username_and_email(username)
                if linked_user is not None:
                    user = linked_user
                    created = False
                else:
                    if self.user_model.objects.filter(
                        **{f"{self.username_field.attname}__iexact": username}
                    ).exists():
                        username = self.get_available_username(username)
                        resolved_username = username
                    create_query = {
                        f"{self.username_field.attname}__iexact": username,
                        "defaults": user_defaults,
                    }
                    if self.username_field.attname not in user_defaults:
                        user_defaults[self.username_field.attname] = username
                    user, created = self.user_model.objects.get_or_create(**create_query)
        self.check_first_super_user(user)
        self.check_for_update(created, user)
        if created and resolved_username is not None:
            setattr(user, self.username_field.name, resolved_username)
        if self.user_changed:
            user.save()

        save_basic_info = auth.get_sso_value("save_basic_github_info")
        if save_basic_info:
            GitHubSSOUser.objects.update_or_create(
                user=user,
                defaults={
                    "github_id": self.get_user_id(),
                    "picture_url": self.get_user_avatar_url(),
                    "user_name": self.get_user_login(),
                },
            )

        return user

    def check_for_update(self, created, user):
        auth = GithubAuth(self.request)
        always_update_user_data = auth.get_sso_value("always_update_user_data")
        if created or always_update_user_data:
            user.first_name = self.first_name
            user.last_name = self.family_name
            setattr(user, self.username_field.name, self.get_user_login())
            setattr(user, self.email_field_name, self.get_user_email())
            user.set_unusable_password()
            self.check_for_permissions(user)
            self.user_changed = True

    def check_first_super_user(self, user):
        auth = GithubAuth(self.request)
        auto_create_first_superuser = auth.get_sso_value("auto_create_first_superuser")
        if auto_create_first_superuser:
            superuser_exists = self.user_model.objects.filter(is_superuser=True).exists()
            if not superuser_exists:
                message_text = _(
                    f"GITHUB_SSO_AUTO_CREATE_FIRST_SUPERUSER is True. "
                    f"Adding SuperUser status to: {self.get_user_name()}"
                )
                messages.add_message(self.request, messages.INFO, message_text)
                logger.warning(message_text)
                user.is_superuser = True
                user.is_staff = True
                self.user_changed = True

    def check_for_permissions(self, user):
        user_email = getattr(user, self.email_field_name)
        auth = GithubAuth(self.request)
        staff_list = auth.get_sso_value("staff_list")
        if (
            user_email in staff_list
            or self.get_user_login() in staff_list
            or "*" in staff_list
        ):
            message_text = _(
                f"User @{self.get_user_login()} ({user_email}) "
                f"in GITHUB_SSO_STAFF_LIST. "
                f"Added Staff Permission."
            )
            messages.add_message(self.request, messages.INFO, message_text)
            logger.debug(message_text)
            user.is_staff = True
        superuser_list = auth.get_sso_value("superuser_list")
        if user_email in superuser_list or self.get_user_login() in superuser_list:
            message_text = _(
                f"User @{self.get_user_login()} ({user_email}) in "
                f"GITHUB_SSO_SUPERUSER_LIST. "
                f"Added SuperUser Permission."
            )
            messages.add_message(self.request, messages.INFO, message_text)
            logger.debug(message_text)
            user.is_superuser = True
            user.is_staff = True

    def find_user(self):
        linked_user = self.get_linked_user()
        if linked_user is not None:
            return linked_user

        auth = GithubAuth(self.request)
        unique_email = auth.get_sso_value("unique_email")
        if unique_email:
            return self.get_user_by_verified_email()
        return self.get_user_by_username_and_email(self.get_user_login())
