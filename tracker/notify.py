"""텔레그램 알림. Secrets 에 TELEGRAM_TOKEN, TELEGRAM_CHAT_ID 가 있을 때만 보낸다."""
from __future__ import annotations

import logging
import os

import requests

log = logging.getLogger(__name__)


def send(lines: list[str]) -> bool:
    token, chat = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not lines:
        return False
    text = "\n".join(lines)
    if not token or not chat:
        log.info("텔레그램 설정 없음. 알림 내용:\n%s", text)
        return False
    url = os.getenv("SITE_URL")
    if url:
        text += f"\n\n대시보드: {url}"
    for i in range(0, len(text), 3800):
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          data={"chat_id": chat, "text": text[i:i + 3800], "disable_web_page_preview": True},
                          timeout=20)
        if not r.ok:
            log.warning("텔레그램 전송 실패: %s", r.text[:200])
            return False
    return True
