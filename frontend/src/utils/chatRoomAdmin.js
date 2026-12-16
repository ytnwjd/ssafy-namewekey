// 채팅방 관리 화면에서 같이 쓰는 값 · 함수

/** 서버 chat_room.name · description 길이와 같다. */
export const ROOM_NAME_MAX = 50
export const ROOM_DESCRIPTION_MAX = 200

/** 방 종류. 반 전체방은 반마다 하나라 이미 있으면 만들 수 없다. */
export const ROOM_TYPES = [
  { value: 'topic', label: '주제방' },
  { value: 'company', label: '기업방' },
  { value: 'all', label: '반 전체방' },
]

/** 방 종류 이름. */
export function roomTypeLabel(roomType) {
  return ROOM_TYPES.find((type) => type.value === roomType)?.label ?? roomType
}

/** 편집 창 초기값. room이 없으면 새 방. */
export function createRoomDraft(room = null) {
  return {
    classId: room?.class?.id ?? null,
    roomType: room?.roomType ?? 'topic',
    name: room?.name ?? '',
    description: room?.description ?? '',
    company: room?.company ?? null,
    isDefault: room?.isDefault ?? false,
  }
}

/** 목록에서 고른 기업인지. 고르지 않고 친 글자만 남아 있으면 문자열이라 false. */
export function isPickedCompany(company) {
  return Number.isInteger(company?.id)
}

/** 저장 전에 화면에서 먼저 막을 문제. 필드 이름 → 안내 문구 (문제가 없으면 빈 객체). */
export function roomDraftErrors(draft, { isNew, needsClass }) {
  const errors = {}
  const name = draft.name.trim()

  if (!name) {
    errors.name = '방 이름을 입력해 주세요.'
  } else if (name.length > ROOM_NAME_MAX) {
    errors.name = `방 이름은 ${ROOM_NAME_MAX}자까지 쓸 수 있어요.`
  }

  if (isNew && needsClass && draft.classId === null) {
    errors.classId = '반을 골라 주세요.'
  }

  if (isNew && draft.roomType === 'company' && !isPickedCompany(draft.company)) {
    errors.company = '목록에서 기업을 골라 주세요.'
  }

  return errors
}

/** 만들기 요청 본문. 기업은 기업방일 때만, 반은 루트일 때만 보낸다. */
export function roomCreatePayload(draft, { isRoot }) {
  return {
    classId: isRoot ? draft.classId : undefined,
    roomType: draft.roomType,
    name: draft.name.trim(),
    description: draft.description.trim(),
    companyId:
      draft.roomType === 'company' && isPickedCompany(draft.company) ? draft.company.id : null,
    // 반 전체방은 서버가 항상 기본 방으로 만든다
    isDefault: draft.roomType === 'all' ? true : draft.isDefault,
  }
}

/** 고치기 요청에 보낼 바뀐 값만. 바뀐 게 없으면 null (반 · 종류 · 기업은 바꿀 수 없다). */
export function changedRoomFields(room, draft) {
  const changes = {}
  const name = draft.name.trim()
  const description = draft.description.trim()

  if (name !== room.name) changes.name = name
  if (description !== room.description) changes.description = description

  return Object.keys(changes).length ? changes : null
}
