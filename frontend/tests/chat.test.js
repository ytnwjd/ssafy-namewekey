import { describe, expect, it } from 'vitest'

import {
  bumpRoom,
  cursorOf,
  draftError,
  lastMessagePreview,
  mergeMessages,
  mergeUnread,
  messageText,
  roomInitial,
  senderInitial,
  senderName,
  setUnread,
  startsDay,
  startsGroup,
  unreadLabel,
} from '@/utils/chat'
import { reconnectDelay, socketUrl } from '@/utils/socket'

const me = { id: 1, name: '나', profileImage: '' }
const friend = { id: 2, name: '친구', profileImage: '' }
const message = (id, sender = me, createdAt = '2026-12-09T10:00:00+09:00', extra = {}) => ({
  id,
  roomId: 7,
  messageType: 'text',
  content: `메시지 ${id}`,
  isHidden: false,
  isDeleted: false,
  sender,
  createdAt,
  ...extra,
})

describe('이전 메시지', () => {
  it('next 주소에서 cursor만 꺼낸다', () => {
    expect(cursorOf('/api/v1/chat-rooms/7/messages/?cursor=cD0xMjM%3D')).toBe('cD0xMjM=')
    expect(cursorOf(null)).toBeNull()
  })

  it('id순으로 합치고 같은 메시지는 한 번만 남긴다', () => {
    const merged = mergeMessages([message(3), message(5)], [message(5), message(1), message(4)])

    expect(merged.map((item) => item.id)).toEqual([1, 3, 4, 5])
  })
})

describe('메시지 보이기', () => {
  it.each([
    [{}, '메시지 1'],
    [{ isHidden: true, content: null }, '관리자가 숨긴 메시지예요.'],
    [{ isDeleted: true, content: null }, '삭제된 메시지예요.'],
  ])('%o → %s', (extra, expected) => {
    expect(messageText(message(1, me, undefined, extra))).toBe(expected)
  })

  it('탈퇴한 사람은 탈퇴한 사용자로 보인다', () => {
    expect(senderName(message(1, null))).toBe('탈퇴한 사용자')
    expect(senderName(message(1, friend))).toBe('친구')
  })

  it('맨 위 메시지와 KST로 날짜가 바뀐 메시지 위에만 날짜를 보인다', () => {
    const late = message(1, me, '2026-12-09T14:59:00Z')

    expect(startsDay(undefined, late)).toBe(true)
    expect(startsDay(late, message(2, me, '2026-12-09T14:59:59Z'))).toBe(false)
    expect(startsDay(late, message(2, me, '2026-12-09T15:00:00Z'))).toBe(true)
  })

  it('날짜가 바뀌면 5분 안에 이어 보내도 이름을 다시 쓴다', () => {
    const late = message(1, me, '2026-12-09T23:59:00+09:00')

    expect(startsGroup(late, message(2, me, '2026-12-10T00:00:00+09:00'))).toBe(true)
  })

  it('같은 사람이 5분 안에 이어 보내면 이름을 다시 쓰지 않는다', () => {
    const first = message(1, me, '2026-12-09T10:00:00+09:00')

    expect(startsGroup(undefined, first)).toBe(true)
    expect(startsGroup(first, message(2, me, '2026-12-09T10:04:59+09:00'))).toBe(false)
    expect(startsGroup(first, message(2, me, '2026-12-09T10:05:01+09:00'))).toBe(true)
    expect(startsGroup(first, message(2, friend, '2026-12-09T10:00:10+09:00'))).toBe(true)
  })
})

describe('보내기', () => {
  it.each([
    ['', '메시지를 입력해 주세요.'],
    ['   \n', '메시지를 입력해 주세요.'],
    ['가'.repeat(1001), '메시지는 1000자까지 보낼 수 있어요.'],
    [` ${'가'.repeat(1000)} `, ''],
  ])('본문 확인 %#', (text, expected) => {
    expect(draftError(text)).toBe(expected)
  })
})

describe('채팅방 목록', () => {
  const rooms = [
    { id: 3, name: '주제방', lastMessageAt: null, lastMessage: null },
    { id: 7, name: '반 전체', lastMessageAt: null, lastMessage: null },
  ]

  it('새 메시지가 온 방을 맨 위로 올린다', () => {
    const bumped = bumpRoom(rooms, message(9, friend))

    expect(bumped.map((room) => room.id)).toEqual([7, 3])
    expect(bumped[0].lastMessage).toEqual({
      id: 9,
      content: '메시지 9',
      senderName: '친구',
      createdAt: '2026-12-09T10:00:00+09:00',
    })
    expect(bumpRoom(rooms, { ...message(9), roomId: 99 })).toBe(rooms)
  })

  it.each([
    [null, '아직 메시지가 없어요.'],
    [{ content: '안녕', senderName: '친구' }, '친구: 안녕'],
    [{ content: null, senderName: '친구' }, '친구: 볼 수 없는 메시지예요.'],
    [{ content: '공지', senderName: null }, '공지'],
  ])('미리보기 %#', (lastMessage, expected) => {
    expect(lastMessagePreview({ lastMessage })).toBe(expected)
  })
})

describe('WebSocket', () => {
  it('https면 wss로 연결하고 토큰을 붙인다', () => {
    const location = { protocol: 'https:', host: 'wekey.example' }

    expect(socketUrl('/ws/chat/7/', { token: 'a.b+c', location })).toBe(
      'wss://wekey.example/ws/chat/7/?token=a.b%2Bc',
    )
    expect(
      socketUrl('/ws/chat/7/', { location: { protocol: 'http:', host: 'localhost:5173' } }),
    ).toBe('ws://localhost:5173/ws/chat/7/')
  })

  it('다시 연결 간격은 두 배씩 늘고 10초를 넘지 않는다', () => {
    const longest = (attempt) => reconnectDelay(attempt, () => 1)
    expect([0, 1, 2, 3, 4, 10].map(longest)).toEqual([1000, 2000, 4000, 8000, 10000, 10000])
  })

  it('다시 연결 간격은 그 단계의 절반~전부 사이로 흩뜨린다', () => {
    expect(reconnectDelay(2, () => 0)).toBe(2000)
    expect(reconnectDelay(2, () => 0.5)).toBe(3000)
    expect(reconnectDelay(10, () => 0)).toBe(5000)
  })
})

describe('unreadLabel', () => {
  it('0이면 배지를 숨긴다', () => {
    expect(unreadLabel(0)).toBe('')
    expect(unreadLabel(undefined)).toBe('')
  })

  it('99개까지는 그대로, 넘으면 99+', () => {
    expect(unreadLabel(1)).toBe('1')
    expect(unreadLabel(99)).toBe('99')
    expect(unreadLabel(100)).toBe('99+')
  })
})

describe('setUnread', () => {
  it('고른 방의 안 읽은 수만 바꾼다', () => {
    const rooms = [
      { id: 1, unreadCount: 3 },
      { id: 2, unreadCount: 5 },
    ]

    expect(setUnread(rooms, 2, 0)).toEqual([
      { id: 1, unreadCount: 3 },
      { id: 2, unreadCount: 0 },
    ])
    expect(rooms[1].unreadCount).toBe(5)
  })
})

describe('아바타 글자', () => {
  it('반 전체방은 "반", 나머지 방은 이름 첫 글자다', () => {
    expect(roomInitial({ roomType: 'all', name: '16기 대전 5반 전체' })).toBe('반')
    expect(roomInitial({ roomType: 'topic', name: ' 코딩 테스트' })).toBe('코')
  })

  it('보낸 사람은 이름의 둘째 글자, 한 글자면 그 글자, 탈퇴했으면 물음표다', () => {
    expect(senderInitial({ sender: { name: '박준호' } })).toBe('준')
    expect(senderInitial({ sender: { name: '나' } })).toBe('나')
    expect(senderInitial({ sender: null })).toBe('?')
  })
})

describe('mergeUnread', () => {
  it('새로 받은 목록의 안 읽은 수만 옮긴다', () => {
    const rooms = [
      { id: 1, name: '전체', unreadCount: 0 },
      { id: 2, name: '스터디', unreadCount: 0 },
    ]

    expect(mergeUnread(rooms, [{ id: 1, name: '바뀐 이름', unreadCount: 3 }])).toEqual([
      { id: 1, name: '전체', unreadCount: 3 },
      { id: 2, name: '스터디', unreadCount: 0 },
    ])
  })

  it('목록에 없는 방은 그대로 둔다', () => {
    const rooms = [{ id: 1, unreadCount: 2 }]

    expect(mergeUnread(rooms, [])).toEqual(rooms)
  })
})
