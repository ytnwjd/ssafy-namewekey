const EMAIL_PATTERN = /^\S+@\S+\.\S+$/

/** 로그인 입력을 확인해 칸별 안내 문구를 돌려준다. 문제가 없으면 빈 객체. */
export function validateLogin({ email, password }) {
  const errors = {}

  if (!EMAIL_PATTERN.test(email.trim())) {
    errors.email = email.trim() ? '이메일 형식을 확인해 주세요.' : '이메일을 입력해 주세요.'
  }

  if (!password) {
    errors.password = '비밀번호를 입력해 주세요.'
  }

  return errors
}

/** 로그인 실패를 화면 문구와 다시 시도할 수 있을 때까지의 시간(초)으로 바꾼다. */
export function toLoginFailure(error) {
  const retryAfter = Number(error.details?.retryAfter)

  if (error.code === 'TOO_MANY_REQUESTS' && retryAfter > 0) {
    return { message: '로그인에 5번 실패해서 잠시 막혔어요.', retryAfter }
  }

  if (error.code === 'LOGIN_FAILED') {
    return { message: `${error.message} (5회 실패 시 10분간 제한)`, retryAfter: 0 }
  }

  return { message: error.message, retryAfter: 0 }
}
