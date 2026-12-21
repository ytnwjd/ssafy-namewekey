import json
from common.bluesky_message import validate_message


def validate_raw(raw):
    validate_message(json.loads(raw))
    return raw
