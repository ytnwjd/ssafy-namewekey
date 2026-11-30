"""최상위 URL. 도메인 API는 /api/v1/ 아래에 등록한다."""

from django.contrib import admin
from django.urls import path
from drf_spectacular.views import SpectacularJSONAPIView, SpectacularSwaggerView

urlpatterns = [
    # /admin은 FE 관리자 화면이 쓸 수 있어 겹치지 않게 둔다
    path("django-admin/", admin.site.urls),
    path("api/schema/", SpectacularJSONAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
]
