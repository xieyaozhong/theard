from __future__ import annotations

from scripts.threads_publisher import publish_text


def publish_reply(parent_threads_id: str, text: str) -> dict:
    return publish_text(text, reply_to=parent_threads_id)
