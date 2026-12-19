"""인증 · 내 정보 · 반 목록 URL."""

from django.urls import path

from apps.accounts import views

urlpatterns = [
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/logout/", views.LogoutView.as_view(), name="logout"),
    path("auth/token/refresh/", views.TokenRefreshView.as_view(), name="token-refresh"),
    path("auth/status/", views.AuthStatusView.as_view(), name="auth-status"),
    path("auth/signup/", views.SignupView.as_view(), name="signup"),
    path("auth/email-check/", views.EmailCheckView.as_view(), name="email-check"),
    path("users/me/", views.MeView.as_view(), name="me"),
    path("classes/", views.ClassroomListView.as_view(), name="class-list"),
]
