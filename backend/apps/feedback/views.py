"""피드백 API."""

from rest_framework import generics
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.throttling import ScopedRateThrottle

from apps.common.parsers import JSONParser
from apps.feedback.serializers import FeedbackCreateSerializer


class FeedbackCreateView(generics.CreateAPIView):
    """베타 피드백 보내기. 승인된 사용자만, 1시간에 10번까지."""

    serializer_class = FeedbackCreateSerializer
    # 스크린샷이 있으면 multipart, 없으면 JSON으로도 보낼 수 있다
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "feedback"

    def perform_create(self, serializer):
        """보낸 사람과 그 사람의 반은 요청 본문이 아니라 로그인 정보로 정한다."""
        user = self.request.user
        serializer.save(user=user, classroom=user.classroom)
