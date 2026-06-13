"""Slack incoming-webhook poster.

Best-effort posting to a Slack incoming webhook URL. Never raises — Slack
failures shouldn't break the calling flow (a payment webhook, etc.). Logs
on failure so we can debug later.
"""

import logging
import os
from typing import Optional

import requests

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT_S = 5


def post_to_slack(
    text: str,
    webhook_url: Optional[str] = None,
    blocks: Optional[list] = None,
) -> None:
    """Send a message to a Slack incoming webhook.

    If ``webhook_url`` is omitted, falls back to ``SLACK_DEFAULT_WEBHOOK_URL``
    in the environment. Pass ``blocks`` for Block Kit formatting; ``text`` is
    used as the fallback notification preview.

    Silently no-ops (with a warning log) when no webhook URL is configured —
    handy in dev/test where Slack alerts aren't wired up.
    """
    url = webhook_url or os.environ.get("SLACK_DEFAULT_WEBHOOK_URL")
    if not url:
        logger.warning("post_to_slack: no webhook URL configured, skipping")
        return

    payload: dict = {"text": text}
    if blocks:
        payload["blocks"] = blocks

    try:
        requests.post(url, json=payload, timeout=_DEFAULT_TIMEOUT_S)
    except Exception as exc:  # noqa: BLE001 — best-effort, never raise
        logger.warning(f"post_to_slack failed: {exc}")
