/** cursor 페이지네이션의 next 주소에서 cursor 값만 꺼낸다. 없으면 null. */
export function cursorOf(next) {
  if (!next) {
    return null
  }

  return new URL(next, 'http://localhost').searchParams.get('cursor')
}
