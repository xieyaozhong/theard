from __future__ import annotations

import time

from scripts.threads_publisher import ContainerRefused, publish_text


def publish_reply(parent_threads_id: str, text: str) -> dict:
    """Threads may not accept a reply right after the parent appears.

    Trying again is safe, because a refused container was never public.
    """
    for pause in (15, 45):
        try:
            return publish_text(text, reply_to=parent_threads_id)
        except ContainerRefused:
            print("::warning::Threads refused the reply container. Trying again.")
            time.sleep(pause)
    return publish_text(text, reply_to=parent_threads_id)
