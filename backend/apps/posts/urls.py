"""자료 공유 API URL."""

from django.urls import path

from apps.posts.views import PostDetailView, PostListCreateView

urlpatterns = [
    path("posts/", PostListCreateView.as_view(), name="post-list"),
    path("posts/<int:pk>/", PostDetailView.as_view(), name="post-detail"),
]
