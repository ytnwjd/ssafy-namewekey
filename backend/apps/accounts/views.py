"""인증 · 내 정보 · 반 목록 API."""

from django.contrib.auth import authenticate
from django.contrib.auth.models import update_last_login
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics
from rest_framework.exceptions import NotAuthenticated
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts import login_limit, tokens
from apps.accounts.models import Classroom, User
from apps.accounts.serializers import (
    AccessSerializer,
    AuthStatusSerializer,
    ClassroomSerializer,
    EmailCheckRequestSerializer,
    EmailCheckResponseSerializer,
    LoginRequestSerializer,
    LoginResponseSerializer,
    MeSerializer,
)
from apps.accounts.signup import (
    SignupFormSerializer,
    SignupResultSerializer,
    create_pending_user,
)
from apps.common.exceptions import BusinessError

NO_STORE = {"Cache-Control": "no-store"}


class PublicAPIView(APIView):
    """비로그인 API. 만료된 access가 붙어 와도 401이 나지 않게 인증을 하지 않는다."""

    authentication_classes = []
    permission_classes = [AllowAny]


class LoginView(PublicAPIView):
    """로그인. 승인 대기 · 거절 사용자도 로그인되고 화면은 status로 나눈다."""

    # 다른 사이트의 form이 로그인 쿠키를 심지 못하게 JSON만 받는다
    parser_classes = [JSONParser]

    @extend_schema(
        request=LoginRequestSerializer,
        responses={
            200: LoginResponseSerializer,
            401: OpenApiResponse(description="이메일 · 비밀번호 불일치 (LOGIN_FAILED)"),
            429: OpenApiResponse(description="5회 연속 실패, 10분 제한 (TOO_MANY_REQUESTS)"),
        },
    )
    def post(self, request):
        """이메일 · 비밀번호를 확인하고 토큰을 발급한다."""
        serializer = LoginRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        count = login_limit.start_attempt(email)
        user = authenticate(request, username=email, password=serializer.validated_data["password"])
        if user is None:
            if count >= login_limit.MAX_FAILURES:
                raise login_limit.LoginLocked(login_limit.LOCK_SECONDS)
            # 가입 여부 · 정지 여부가 드러나지 않게 문구를 하나로 쓴다
            raise BusinessError("LOGIN_FAILED", "이메일 또는 비밀번호가 올바르지 않아요.", 401)

        login_limit.clear_attempts(email)
        update_last_login(None, user)
        refresh = RefreshToken.for_user(user)
        data = {"access": str(refresh.access_token), "user": user}
        response = Response(LoginResponseSerializer(data).data, headers=NO_STORE)
        tokens.set_refresh_cookie(response, refresh)
        return response


class TokenRefreshView(PublicAPIView):
    """토큰 재발급. 앱 시작 시 로그인 복구에도 쓴다."""

    @extend_schema(
        request=None,
        responses={
            200: AccessSerializer,
            401: OpenApiResponse(description="refresh 없음 · 만료 · 폐기 (TOKEN_INVALID)"),
        },
    )
    def post(self, request):
        """refresh 쿠키를 회전하고 새 access를 돌려준다."""
        raw_token = request.COOKIES.get(tokens.REFRESH_COOKIE)
        if not raw_token:
            raise NotAuthenticated()
        # 실패해도 쿠키는 지우지 않는다. 다른 탭이 방금 받은 새 쿠키를 지울 수 있다
        refresh = tokens.rotate_refresh(raw_token)
        response = Response({"access": str(refresh.access_token)}, headers=NO_STORE)
        tokens.set_refresh_cookie(response, refresh)
        return response


class LogoutView(APIView):
    """로그아웃. 승인 대기 · 거절 사용자도 쓸 수 있다."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={200: None})
    def post(self, request):
        """refresh를 폐기하고 쿠키를 지운다."""
        raw_token = request.COOKIES.get(tokens.REFRESH_COOKIE)
        if raw_token:
            tokens.revoke_refresh(raw_token)
        response = Response()
        tokens.delete_refresh_cookie(response)
        return response


class AuthStatusView(APIView):
    """가입 승인 상태. 승인 대기 · 거절 사용자도 쓸 수 있다."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=AuthStatusSerializer)
    def get(self, request):
        """승인 상태와 거절 사유를 돌려준다."""
        return Response(AuthStatusSerializer(request.user).data)


class SignupView(PublicAPIView):
    """회원가입. 승인 대기 상태로 만들고 로그인은 하지 않는다."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=SignupFormSerializer,
        responses={
            201: SignupResultSerializer,
            409: OpenApiResponse(description="이미 가입한 이메일 (EMAIL_DUPLICATED)"),
        },
    )
    def post(self, request):
        """입력값을 검증하고 가입을 신청한다."""
        serializer = SignupFormSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = create_pending_user(serializer.validated_data)
        return Response(SignupResultSerializer(user).data, status=201)


class EmailCheckView(PublicAPIView):
    """이메일 중복 확인."""

    @extend_schema(request=EmailCheckRequestSerializer, responses=EmailCheckResponseSerializer)
    def post(self, request):
        """가입에 쓸 수 있는 이메일인지 돌려준다."""
        serializer = EmailCheckRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        return Response({"is_available": not User.objects.filter(email=email).exists()})


class MeView(APIView):
    """내 정보. 인증 가드가 status를 봐야 해서 승인 대기 · 거절 사용자도 쓸 수 있다."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=MeSerializer)
    def get(self, request):
        """내 기본 정보를 돌려준다."""
        return Response(MeSerializer(request.user).data)


@extend_schema(tags=["auth"])
class ClassroomListView(generics.ListAPIView):
    """회원가입 화면의 반 목록. 드롭다운이라 페이지를 나누지 않는다."""

    authentication_classes = []
    permission_classes = [AllowAny]
    pagination_class = None
    serializer_class = ClassroomSerializer
    queryset = Classroom.objects.filter(is_active=True).order_by(
        "-cohort", "region", "class_number"
    )
