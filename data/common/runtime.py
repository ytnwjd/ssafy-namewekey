"""주기 실행 프로그램(main.py, producer/main.py)이 함께 쓰는 종료 처리."""

import logging
import signal
import threading
import time

logger = logging.getLogger(__name__)


class StopController:
    """첫 신호는 '진행 중인 작업을 마치고 종료', 두 번째 신호는 즉시 중단(KeyboardInterrupt)."""

    def __init__(self) -> None:
        self.event = threading.Event()

    def handle(self, signum, _frame) -> None:
        if self.event.is_set():
            logger.warning("second stop signal received, aborting now")
            raise KeyboardInterrupt
        logger.info("stop signal (%s) received, finishing current work before exit", signum)
        self.event.set()

    def install(self) -> None:
        signal.signal(signal.SIGINT, self.handle)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, self.handle)

    @property
    def stopped(self) -> bool:
        return self.event.is_set()

    def wait(self, seconds: float) -> bool:
        """seconds 동안 대기. 중간에 정지 신호가 오면 True를 반환한다.

        Windows에서도 Ctrl+C에 바로 반응하도록 1초 단위로 나눠 기다린다.
        """
        deadline = time.monotonic() + seconds
        while (remaining := deadline - time.monotonic()) > 0:
            if self.event.wait(min(1.0, remaining)):
                return True
        return self.event.is_set()
