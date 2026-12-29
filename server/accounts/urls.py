from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from . import auth, signup

urlpatterns = [
    path("auth/token", TokenObtainPairView.as_view(), name="auth-token"),
    path("auth/token/refresh", TokenRefreshView.as_view(), name="auth-token-refresh"),
    path("auth/logout", auth.logout, name="auth-logout"),
    path("auth/me", auth.me, name="auth-me"),
    path("auth/me/password", auth.change_password, name="auth-password"),
    path("auth/activate", auth.activate, name="auth-activate"),
    path("auth/signup", signup.signup, name="auth-signup"),
    path("auth/password/forgot", auth.forgot_password, name="auth-password-forgot"),
    path("auth/password/reset", auth.reset_password, name="auth-password-reset"),
]
