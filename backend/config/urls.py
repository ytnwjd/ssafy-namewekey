"""최상위 URL. 도메인 API는 /api/v1/ 아래에 등록한다."""

from django.contrib import admin
from django.urls import include, path, re_path
from drf_spectacular.views import SpectacularJSONAPIView, SpectacularSwaggerView

from apps.common.exceptions import api_not_found

urlpatterns = [
    # /admin은 FE 관리자 화면이 쓸 수 있어 겹치지 않게 둔다
    path("django-admin/", admin.site.urls),
    path("api/schema/", SpectacularJSONAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.adminpanel.urls")),
    path("api/v1/", include("apps.profiles.urls")),
    path("api/v1/", include("apps.feedback.urls")),
    path("api/v1/", include("apps.wiki.urls")),
    path("api/v1/", include("apps.posts.urls")),
    path("api/v1/", include("apps.main.urls")),
    path("api/v1/", include("apps.chat.urls")),
    path("api/v1/", include("apps.jobs.urls")),
    path("api/v1/", include("apps.companies.urls")),
    path("api/v1/", include("apps.cover_letters.urls")),
    path("api/v1/", include("apps.search.urls")),
    # 항상 마지막에 둔다. 등록되지 않은 API도 공통 에러 형식으로 응답한다
    re_path(r"^api/(?:.*/)?$", api_not_found),
]

handler500 = "apps.common.exceptions.server_error"

from django.urls import include as trend_include, path as trend_path

urlpatterns.insert(
    0, trend_path("api/trends/", trend_include("apps.trends.urls"))
)
