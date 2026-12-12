"""채팅 테스트 파일이 같이 쓰는 fixture. 정의는 test_rooms_messages.py에 있다."""

from apps.chat.tests.test_rooms_messages import classroom, me, other_classroom, room

__all__ = ["classroom", "me", "other_classroom", "room"]
