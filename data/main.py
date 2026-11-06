"""collect -> save 주기 실행 (통합 단계에서 작성).

TODO:
- 설정된 수집원 목록을 돌며 collector.collect.collect() -> storage.repository.save()
- COLLECT_INTERVAL_SECONDS(.env, 기본 600)마다 반복. --once 옵션이면 한 번만 실행
- Ctrl+C(SIGINT) 시 진행 중인 배치를 마치고 정상 종료
- 실행마다 수집원별 요약(가져온 수/신규/갱신/변경 없음/실패) 로그 출력
"""


def _main() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    _main()
