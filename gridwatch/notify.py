"""Alerts. Telegram works today for free. For WhatsApp you need a Meta WhatsApp Business
(Cloud API) account with approved templates - add a send_whatsapp() here when you have it."""
import logging

import httpx

log = logging.getLogger(__name__)


def send(site, text, settings):
    log.info("ALERT [%s] %s", site["name"], text)
    if settings.telegram_bot_token and site["telegram_chat_id"]:
        try:
            httpx.post(
                f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
                json={"chat_id": site["telegram_chat_id"], "text": text},
                timeout=10,
            )
        except Exception as e:
            log.warning("Telegram send failed: %s", e)
