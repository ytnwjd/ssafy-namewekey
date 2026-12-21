"""Jetstream v1 이벤트를 WeKey Bluesky Payload로 변환한다."""

from common.bluesky_message import (
    BlueskyMessageError,
    utc_milliseconds,
)


POST_COLLECTION = "app.bsky.feed.post"


def _quoted_uri(record: dict) -> str | None:
    embed = record.get("embed")

    if not isinstance(embed, dict):
        return None

    embed_type = embed.get("$type")

    if embed_type == "app.bsky.embed.recordWithMedia":
        embed = embed.get("record")

        if not isinstance(embed, dict):
            return None

    reference = embed.get("record")

    if not isinstance(reference, dict):
        return None

    return reference.get("uri")


def _parent_uri(record: dict) -> str | None:
    reply = record.get("reply")

    if not isinstance(reply, dict):
        return None

    parent = reply.get("parent")

    if not isinstance(parent, dict):
        return None

    return parent.get("uri")


def _normalize_tags(values: object) -> list[str]:
    if not isinstance(values, list):
        return []

    result = []

    for value in values:
        if not isinstance(value, str):
            continue

        tag = value.strip().lstrip("#")

        if (
            not tag
            or len(tag) > 200
            or any(char.isspace() for char in tag)
            or "#" in tag
            or tag in result
        ):
            continue

        result.append(tag)

        if len(result) == 50:
            break

    return result


def convert_event(event: dict) -> dict | None:
    """対象外イベントは None、対象投稿は Payload を返す。"""

    if not isinstance(event, dict):
        raise BlueskyMessageError("event must be an object")

    if event.get("kind") != "commit":
        return None

    commit = event.get("commit")

    if not isinstance(commit, dict):
        raise BlueskyMessageError("missing commit")

    if commit.get("operation") != "create":
        return None

    if commit.get("collection") != POST_COLLECTION:
        return None

    record = commit.get("record")

    if not isinstance(record, dict):
        raise BlueskyMessageError("missing record")

    text = record.get("text")

    if not isinstance(text, str) or not text.strip():
        return None

    did = event.get("did")
    rkey = commit.get("rkey")
    cid = commit.get("cid")
    created_at = record.get("createdAt")

    if not all(
        isinstance(value, str) and value.strip()
        for value in (did, rkey, cid, created_at)
    ):
        raise BlueskyMessageError("missing post metadata")

    payload = {
        "uri": f"at://{did}/{POST_COLLECTION}/{rkey}",
        "cid": cid,
        "text": text,
        "created_at": utc_milliseconds(created_at),
    }

    langs = record.get("langs")

    if isinstance(langs, list):
        payload["langs"] = list(dict.fromkeys(
            lang for lang in langs
            if isinstance(lang, str) and 2 <= len(lang) <= 63
        ))[:10]

    tags = _normalize_tags(record.get("tags"))

    if tags:
        payload["tags"] = tags

    parent_uri = _parent_uri(record)

    if parent_uri is not None:
        payload["reply_parent_uri"] = parent_uri

    quoted_uri = _quoted_uri(record)

    if quoted_uri is not None:
        payload["quoted_post_uri"] = quoted_uri

    return payload
