"""이미 있는 반에 반 전체방을 만들고, 승인된 사용자를 넣는다.

채팅 모델보다 먼저 승인된 사용자가 있어서 필요. 새 승인은 승인 API가 넣는다.
apps.chat.services를 가져오지 않고 그 시점 규칙(방 이름)을 여기에 복사해 둔다.
되돌려도 만든 방은 지우지 않는다.
"""

from django.db import migrations


def backfill(apps, schema_editor):
    """반마다 전체방을 만들고 그 반의 승인된 활성 사용자를 참여시킨다."""
    db = schema_editor.connection.alias
    Classroom = apps.get_model("accounts", "Classroom")
    User = apps.get_model("accounts", "User")
    ChatRoom = apps.get_model("chat", "ChatRoom")
    ChatRoomMember = apps.get_model("chat", "ChatRoomMember")

    for classroom in Classroom.objects.using(db).order_by("id"):
        room, _ = ChatRoom.objects.using(db).get_or_create(
            classroom=classroom,
            name=f"{classroom.name} 전체"[:50],
            defaults={"room_type": "all", "is_default": True},
        )

        # 대기 · 거절 · 정지 사용자는 넣지 않는다. get_or_create라 다시 돌려도 중복이 없다
        users = User.objects.using(db).filter(
            classroom=classroom, status="approved", is_active=True
        )
        for user in users.order_by("id"):
            ChatRoomMember.objects.using(db).get_or_create(room=room, user=user)


class Migration(migrations.Migration):
    dependencies = [("chat", "0001_initial")]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
