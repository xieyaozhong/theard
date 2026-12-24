"""Threads Graph requests. Never log URLs, response bodies or credentials."""
from __future__ import annotations

import json
import os
import re
import time
from urllib import error, parse, request

from scripts.threads_connection import BASE


class ThreadsPublishError(RuntimeError):
    pass


class ContainerRefused(ThreadsPublishError):
    """Threads rejected an unpublished container, so nothing is public."""


def _send(req: request.Request) -> dict:
    try:
        with request.urlopen(req, timeout=30) as response:
            result = json.load(response)
    except error.HTTPError as exc:
        # Graph messages can contain credentials. Keep only numeric diagnostics.
        info = f"HTTP {exc.code}"
        try:
            details = json.load(exc)["error"]
            for key in ("code", "error_subcode"):
                if isinstance(details.get(key), int):
                    info += f" {key}={details[key]}"
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        raise ThreadsPublishError(info) from None
    except (OSError, ValueError):
        raise ThreadsPublishError("Network failure or invalid response. Check Threads before retrying.") from None
    if not isinstance(result, dict) or "error" in result:
        raise ThreadsPublishError("Unexpected Threads API response.")
    return result


def _token() -> str:
    token = os.environ.get("THREADS_ACCESS_TOKEN", "").strip()
    if not token:
        raise ThreadsPublishError("Missing Threads access token.")
    return token


def get_json(path: str, params: dict) -> dict:
    return _send(request.Request(
        f"{BASE}/{path}?{parse.urlencode(params)}",
        headers={"Authorization": "Bearer " + _token(), "Accept": "application/json"},
    ))


def _post(endpoint: str, fields: dict) -> dict:
    user_id = os.environ.get("THREADS_USER_ID", "").strip()
    if not re.fullmatch(r"[0-9]+", user_id):
        raise ThreadsPublishError("Missing or invalid Threads account ID.")
    data = parse.urlencode({**fields, "access_token": _token()}).encode("utf-8")
    result = _send(request.Request(f"{BASE}/{user_id}/{endpoint}", data=data, method="POST"))
    if not re.fullmatch(r"[0-9]+", str(result.get("id", ""))):
        raise ThreadsPublishError("Threads returned no valid ID. Inspect the account before retrying.")
    return result


def create_container(text: str, *, reply_to: str | None = None, topic_tag: str | None = None,
                     poll: list[str] | None = None, image: dict | None = None) -> str:
    if not text.strip() or len(text) > 500:
        raise ThreadsPublishError("Expected 1–500 characters.")
    if image:
        if not re.fullmatch(r"https://[A-Za-z0-9./_-]+\.png", image["url"]) or poll:
            raise ThreadsPublishError("Expected a public PNG address and no poll.")
        fields = {"media_type": "IMAGE", "image_url": image["url"], "alt_text": image["alt"], "text": text}
    else:
        fields = {"media_type": "TEXT", "text": text, "auto_publish_text": "false"}
    if poll:
        fields["poll_attachment"] = json.dumps(
            {f"option_{letter}": option for letter, option in zip("abcd", poll)}, ensure_ascii=False)
    if reply_to is not None:
        if not re.fullmatch(r"[0-9]+", reply_to):
            raise ThreadsPublishError("Invalid reply target.")
        fields["reply_to_id"] = reply_to
    if topic_tag is not None:
        if not re.fullmatch(r"[^.&#\r\n\t]{1,50}", topic_tag):
            raise ThreadsPublishError("Invalid topic tag.")
        fields["topic_tag"] = topic_tag
    try:
        cid = str(_post("threads", fields)["id"])
    except ThreadsPublishError as exc:
        if str(exc).startswith("HTTP 400"):
            raise ContainerRefused(str(exc)) from None
        raise
    # No write retries. A timeout may mean the server already accepted the request.
    # Text is usually ready within seconds, and a quick reply keeps the offers next to a new post.
    for pause in (0, 10, 20, 30, 60, 60, 60):
        time.sleep(pause)
        status = get_json(cid, {"fields": "status"}).get("status")
        if status == "FINISHED":
            return cid
        if status != "IN_PROGRESS":
            raise ContainerRefused("Container not ready. Inspect Threads before retrying.")
    raise ThreadsPublishError("Threads processing timed out.")


def publish_text(text: str, *, reply_to: str | None = None) -> dict:
    return _post("threads_publish", {"creation_id": create_container(text, reply_to=reply_to)})


def publish_main(text: str, *, topic_tag: str | None = None, poll: list[str] | None = None,
                 image: dict | None = None) -> dict:
    """Publish once. Give up the topic, then the image, if Threads refuses the private container."""
    variants = [(tag, picture) for picture in ([image, None] if image else [None])
                for tag in ([topic_tag, None] if topic_tag else [None])]
    while True:
        tag, picture = variants.pop(0)
        try:
            cid = create_container(text, topic_tag=tag, poll=poll, image=picture)
        except ContainerRefused:
            if not variants:
                raise
            print("::warning::Threads refused the topic or the image. Trying a simpler post.")
        else:
            return _post("threads_publish", {"creation_id": cid})
