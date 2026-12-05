"""Auth URL routing under /api/auth/*."""
from django.urls import path

from apps.accounts.views import (
    CsrfBootstrapView,
    CurrentUserView,
    LoginView,
    LogoutView,
    RefreshTokenView,
)

urlpatterns = [
    path("csrf", CsrfBootstrapView.as_view(), name="auth-csrf"),
    path("login", LoginView.as_view(), name="auth-login"),
    path("refresh", RefreshTokenView.as_view(), name="auth-refresh"),
    path("logout", LogoutView.as_view(), name="auth-logout"),
    path("me", CurrentUserView.as_view(), name="auth-me"),
]
