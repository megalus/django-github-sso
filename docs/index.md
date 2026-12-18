![](images/django-github-sso.png)

# Welcome to Django GitHub SSO

## Motivation

This library aims to simplify the process of authenticating users with GitHub in Django Admin pages,
inspired by libraries like [django-admin-sso](https://github.com/matthiask/django-admin-sso/)

## Why another library?

* This library aims for _simplicity_ and ease of use. [django-allauth](https://github.com/pennersr/django-allauth) is
  _de facto_ solution for Authentication in Django, but add lots of boilerplate, specially the html templates.
  **Django-GitHub-SSO** just add the "Login with Google" button in the default login page.

    === "Light Mode"
        ![](images/django_login_with_github_light.png)

    === "Dark Mode"
        ![](images/django_login_with_github_dark.png)

---

## Install

```shell
pip install django-github-sso
```

!!! info "Currently this project supports:"
    * Python 3.11, 3.12, 3.13, 3.14 and 3.15
    * Django 5.2, 6.0 and 6.1

    Python 3.15 requires Django 6.1.3 or newer.
    Older python/django versions are not supported.
