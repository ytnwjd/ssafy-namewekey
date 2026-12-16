"""관리자 URL. 모두 /api/v1/admin/ 아래에 둔다."""

from django.urls import path

from apps.adminpanel import views

# 가입 승인. 반장은 자기 반, 루트는 모든 반
signup_urlpatterns = [
    # GET 승인 대기 목록 (?class_id=는 루트만)
    path(
        "admin/signup-requests/",
        views.SignupRequestListView.as_view(),
        name="admin-signup-request-list",
    ),
    # POST 승인 · 거절
    path(
        "admin/signup-requests/<int:pk>/decision/",
        views.SignupDecisionView.as_view(),
        name="admin-signup-decision",
    ),
]

# 피드백 관리. 루트만
feedback_urlpatterns = [
    # GET 피드백 목록 (?status= · ?class_id=)
    path("admin/feedback/", views.FeedbackListView.as_view(), name="admin-feedback-list"),
    # PATCH 처리 상태 · 메모 변경
    path(
        "admin/feedback/<int:pk>/",
        views.FeedbackUpdateView.as_view(),
        name="admin-feedback-update",
    ),
    # GET 스크린샷 파일 (공개 /media/ 주소 대신 이 API로만 준다)
    path(
        "admin/feedback/<int:pk>/screenshot/",
        views.FeedbackScreenshotView.as_view(),
        name="admin-feedback-screenshot",
    ),
]

# 금칙어 관리. 반장은 자기 반 단어, 루트는 모든 반 단어까지
banned_word_urlpatterns = [
    # GET 목록 · POST 추가
    path(
        "admin/banned-words/",
        views.BannedWordListCreateView.as_view(),
        name="admin-banned-word-list",
    ),
    # DELETE 삭제
    path(
        "admin/banned-words/<int:pk>/",
        views.BannedWordDeleteView.as_view(),
        name="admin-banned-word-delete",
    ),
]

# 반장 지정 · 해제. 루트만
class_leader_urlpatterns = [
    # GET 반 구성원 목록 (반장 먼저)
    path(
        "admin/classes/<int:pk>/members/",
        views.ClassMemberListView.as_view(),
        name="admin-class-member-list",
    ),
    # PATCH 역할 변경 (leader · member)
    path(
        "admin/classes/<int:pk>/members/<int:user_id>/",
        views.ClassMemberRoleView.as_view(),
        name="admin-class-member-role",
    ),
]

# 공지 관리. 반장은 자기 반 공지, 루트는 모든 반 공지까지
notice_urlpatterns = [
    # GET 목록 (?class_id=는 루트만, ?is_active=) · POST 등록
    path("admin/notices/", views.NoticeListCreateView.as_view(), name="admin-notice-list"),
    # PATCH 수정 · 내리기
    path("admin/notices/<int:pk>/", views.NoticeUpdateView.as_view(), name="admin-notice-update"),
]

# 채팅방 관리. 반장은 자기 반 방, 루트는 모든 반 방
chat_room_urlpatterns = [
    # GET 목록 (?class_id=는 루트만) · POST 만들기
    path(
        "admin/chat-rooms/",
        views.ChatRoomAdminListCreateView.as_view(),
        name="admin-chat-room-list",
    ),
    # PATCH 이름 · 설명 · 닫기
    path(
        "admin/chat-rooms/<int:pk>/",
        views.ChatRoomAdminUpdateView.as_view(),
        name="admin-chat-room-update",
    ),
    # GET 기업방에 고를 기업 (?q=)
    path("admin/companies/", views.CompanyOptionListView.as_view(), name="admin-company-options"),
]

urlpatterns = (
    signup_urlpatterns
    + feedback_urlpatterns
    + banned_word_urlpatterns
    + class_leader_urlpatterns
    + notice_urlpatterns
    + chat_room_urlpatterns
)
