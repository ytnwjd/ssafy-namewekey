"""Bluesky URI 최초 관측 판단 로직."""

from dataclasses import dataclass
from enum import Enum

from common.bluesky_message import validate_message


class DedupAction(str, Enum):
    NEW = "new"
    DUPLICATE = "duplicate"
    CID_CHANGED = "cid_changed"


@dataclass(frozen=True)
class SeenPost:
    uri: str
    first_cid: str


def classify_post(
    message: dict,
    previous: SeenPost | None,
) -> tuple[DedupAction, SeenPost]:
    """현재 게시글과 해당 URI의 이전 상태를 비교한다."""
    validate_message(message)

    payload = message["payload"]
    uri = payload["uri"]
    cid = payload["cid"]

    if previous is None:
        return DedupAction.NEW, SeenPost(
            uri=uri,
            first_cid=cid,
        )

    if previous.uri != uri:
        raise ValueError("State URI mismatch")

    if previous.first_cid == cid:
        return DedupAction.DUPLICATE, previous

    return DedupAction.CID_CHANGED, previous
