from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from typing import Any

import httpx
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langsmith import traceable

from app.config import get_settings
from app.db import (
    find_customer_by_name,
    get_customer_record,
    save_whatsapp_log,
    upsert_customer_record,
)

_WORD_DIGITS = {
    "zero": "0",
    "oh": "0",
    "o": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
}


def extract_spoken_mobile(text: str) -> str:
    """
    Extract a mobile number from either digits (e.g. '98765 43210') or spoken
    number words (e.g. 'nine eight seven six five four three two one zero' or 'double nine').
    """
    digit_match = re.search(r"(?:\+?\d[\d\s\-]{8,14}\d)", text or "")
    if digit_match:
        normalized = normalize_mobile(digit_match.group(0))
        if len(re.sub(r"\D", "", normalized)) >= 10:
            return normalized

    tokens = re.findall(r"[a-zA-Z0-9]+", (text or "").lower())
    collected: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in {"double", "triple"} and i + 1 < len(tokens) and tokens[i + 1] in _WORD_DIGITS:
            repeat = 2 if tok == "double" else 3
            collected.extend(_WORD_DIGITS[tokens[i + 1]] * repeat)
            i += 2
            continue
        if tok in _WORD_DIGITS:
            collected.append(_WORD_DIGITS[tok])
        elif tok.isdigit():
            collected.append(tok)
        else:
            if len("".join(collected)) >= 10:
                break
            collected.clear()
        i += 1

    joined = "".join(collected)
    if len(joined) >= 10:
        return normalize_mobile(joined[-12:] if len(joined) > 10 else joined)
    return ""


def normalize_mobile(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10:
        return f"+91{digits}"
    if len(digits) > 10 and not raw.strip().startswith("+"):
        return f"+{digits}"
    return f"+{digits}" if digits else ""


@traceable(name="dispatch_whatsapp_message")
async def _dispatch_whatsapp_async(mobile: str, body: str) -> dict[str, Any]:
    settings = get_settings()
    provider = settings.whatsapp_provider

    if provider == "meta":
        if not settings.whatsapp_access_token or not settings.whatsapp_phone_number_id:
            return {
                "status": "error",
                "provider": "meta",
                "error": "Missing WHATSAPP_ACCESS_TOKEN or WHATSAPP_PHONE_NUMBER_ID in .env",
            }
        url = (
            f"https://graph.facebook.com/v21.0/"
            f"{settings.whatsapp_phone_number_id}/messages"
        )
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {settings.whatsapp_access_token}",
                    "Content-Type": "application/json",
                },
                json={
                    "messaging_product": "whatsapp",
                    "to": mobile.lstrip("+"),
                    "type": "text",
                    "text": {"preview_url": True, "body": body},
                },
            )
        return {
            "status": "sent" if resp.is_success else "failed",
            "provider": "meta",
            "http_status": resp.status_code,
            "response": resp.json() if resp.content else {},
        }

    if provider == "twilio":
        if (
            not settings.twilio_account_sid
            or not settings.twilio_auth_token
            or not settings.twilio_whatsapp_from
        ):
            return {
                "status": "error",
                "provider": "twilio",
                "error": "Missing Twilio WhatsApp credentials in .env",
            }
        url = (
            f"https://api.twilio.com/2010-04-01/Accounts/"
            f"{settings.twilio_account_sid}/Messages.json"
        )
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                url,
                auth=(settings.twilio_account_sid, settings.twilio_auth_token),
                data={
                    "From": f"whatsapp:{normalize_mobile(settings.twilio_whatsapp_from)}",
                    "To": f"whatsapp:{mobile}",
                    "Body": body,
                },
            )
        return {
            "status": "sent" if resp.is_success else "failed",
            "provider": "twilio",
            "http_status": resp.status_code,
            "response": resp.json() if resp.content else {},
        }

    if provider == "webhook":
        if not settings.whatsapp_webhook_url:
            return {
                "status": "error",
                "provider": "webhook",
                "error": "Missing WHATSAPP_WEBHOOK_URL in .env",
            }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                settings.whatsapp_webhook_url,
                json={"mobile": mobile, "message": body},
            )
        return {
            "status": "sent" if resp.is_success else "failed",
            "provider": "webhook",
            "http_status": resp.status_code,
        }

    return {
        "status": "mock_sent",
        "provider": "mock",
        "note": "Set WHATSAPP_PROVIDER=meta|twilio|webhook in .env for live delivery.",
    }


@tool
@traceable(name="tool_send_whatsapp_link")
async def send_whatsapp_link(
    config: RunnableConfig,
    mobile_number: str = "",
    customer_name: str = "",
    topic: str = "",
    link: str = "",
) -> str:
    """
    Send the official SSEI website link to a student's WhatsApp mobile number in real time.
    If mobile_number is omitted, automatically fetches the number stored in the database
    for the current conversation thread (or matches by customer_name).
    """
    settings = get_settings()
    thread_id = (config.get("configurable") or {}).get("thread_id", "default")
    stored = await asyncio.to_thread(get_customer_record, thread_id)

    target_raw = mobile_number.strip() or stored.get("mobile", "")
    if not target_raw and (customer_name.strip() or stored.get("name", "")):
        prior = await asyncio.to_thread(
            find_customer_by_name, customer_name.strip() or stored.get("name", "")
        )
        if prior:
            target_raw = prior.get("mobile", "")

    normalized = normalize_mobile(target_raw)
    if len(re.sub(r"\D", "", normalized)) < 10:
        return (
            "MISSING_MOBILE: No valid 10-digit WhatsApp number is stored for this caller yet. "
            "Politely ask the student for their WhatsApp mobile number so we can send the link."
        )

    await asyncio.to_thread(
        upsert_customer_record,
        thread_id=thread_id,
        name=customer_name,
        mobile=normalized,
    )

    target_link = link.strip() or settings.ssei_site_url
    topic_note = f" regarding {topic.strip()}" if topic.strip() else ""
    body = (
        f"Hello from SSEI (Sanjay Saraf Educational Institute)! "
        f"Here is our official website link{topic_note}: {target_link}"
    )

    delivery = await _dispatch_whatsapp_async(normalized, body)
    await asyncio.to_thread(
        save_whatsapp_log,
        thread_id=thread_id,
        mobile=normalized,
        link=target_link,
        provider=delivery.get("provider", settings.whatsapp_provider),
        status=delivery.get("status", "unknown"),
        response=delivery,
    )

    return (
        f"WHATSAPP_RESULT: status={delivery.get('status')}, "
        f"provider={delivery.get('provider')}, mobile={normalized}, "
        f"link={target_link}, timestamp={datetime.now(timezone.utc).isoformat()}"
    )


@tool
@traceable(name="tool_save_customer_contact")
async def save_customer_contact(
    config: RunnableConfig,
    name: str = "",
    mobile_number: str = "",
    preferred_timing: str = "",
    query: str = "",
) -> str:
    """
    Save or update the student's contact memory (name, WhatsApp mobile number, preferred
    contact timing, and query) in the SSEI lead memory database.
    """
    thread_id = (config.get("configurable") or {}).get("thread_id", "default")
    normalized = normalize_mobile(mobile_number) if mobile_number.strip() else ""
    updated = await asyncio.to_thread(
        upsert_customer_record,
        thread_id=thread_id,
        name=name,
        mobile=normalized,
        timing=preferred_timing,
        query=query,
    )
    return (
        f"CUSTOMER_MEMORY_UPDATED: name={updated['name'] or 'unknown'}, "
        f"mobile={updated['mobile'] or 'unknown'}, "
        f"timing={updated['timing'] or 'not specified'}"
    )
