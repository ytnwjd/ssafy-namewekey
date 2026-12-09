"""금칙어 필터. 위키 · 자료 글 · 채팅 메시지를 저장하기 전에 부른다.

- 켜져 있는 단어 중 모든 반 단어(class_id null)와 그 반 단어로 검사한다.
- 대소문자를 무시하고 공백을 모두 뺀 뒤 비교해서 "바 보"처럼 띄어 써도 걸린다.
- 걸리면 저장을 막으므로 걸린 기록은 남기지 않는다 
"""

from django.db.models import Q

from apps.common.exceptions import BusinessError
from apps.common.models import BannedWord


def normalize_word(word):
    """저장할 금칙어 모양. 앞뒤 공백을 빼고 공백을 하나로 줄이고 소문자로 바꾼다."""
    return " ".join(word.split()).lower()


def _compact(text):
    """비교용 문자열. 공백을 모두 빼고 소문자로 바꾼다."""
    return "".join(text.split()).lower()


def find_banned_word(*texts, classroom_id=None):
    """texts에 들어 있는 금칙어 하나를 돌려준다. 없으면 None.

    classroom_id가 없으면(기업 위키처럼 반이 없는 글) 모든 반 단어만 검사한다.
    """
    scope = Q(classroom__isnull=True)

    if classroom_id is not None:
        scope |= Q(classroom_id=classroom_id)

    words = BannedWord.objects.filter(scope, is_active=True).values_list("word", flat=True)
    compacted = [_compact(text) for text in texts if text]

    # 긴 단어부터 봐서 "나쁜말"과 "나쁜"이 둘 다 있으면 더 구체적인 쪽을 알려 준다
    for word in sorted(words, key=lambda word: (-len(word), word)):
        key = _compact(word)

        if key and any(key in text for text in compacted):
            return word

    return None


def check_banned_words(*texts, classroom_id=None):
    """금칙어가 있으면 400 BANNED_WORD_INCLUDED를 낸다. 걸린 단어는 details.word로 준다."""
    word = find_banned_word(*texts, classroom_id=classroom_id)

    if word is not None:
        raise BusinessError(
            "BANNED_WORD_INCLUDED",
            f"쓸 수 없는 단어가 있어요: {word}",
            400,
            details={"word": word},
        )
