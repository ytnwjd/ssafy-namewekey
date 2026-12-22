"""자료 공유 API URL."""

from django.urls import path

from apps.posts.ai_views import PostAiDraftView, PostAiTagsView, PostAiUsageView
from apps.posts.views import PostDetailView, PostLikeView, PostListCreateView

urlpatterns = [
    path("posts/", PostListCreateView.as_view(), name="post-list"),
    path("posts/ai/usage/", PostAiUsageView.as_view(), name="post-ai-usage"),
    path("posts/ai/draft/", PostAiDraftView.as_view(), name="post-ai-draft"),
    path("posts/ai/tags/", PostAiTagsView.as_view(), name="post-ai-tags"),
    path("posts/<int:pk>/", PostDetailView.as_view(), name="post-detail"),
    path("posts/<int:pk>/like/", PostLikeView.as_view(), name="post-like"),
]
