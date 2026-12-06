import logging
import os

import requests

OPENAI_URL = "https://api.openai.com/v1/chat/completions"
DEFAULT_MODEL = "gpt-5.4-nano"
KEY_TIMEOUT_SECONDS = 10
AI_TIMEOUT_SECONDS = 30

logger = logging.getLogger(__name__)

# The AI key is fetched from the class key service the first time it is needed
# and kept in memory only. It is never written to disk, logged, or sent to the browser.
_cached_key = None


class AIError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def fetch_ai_key():
    class_key = os.getenv("CLASS_API_KEY")
    service_url = os.getenv("KEY_SERVICE_URL")
    if not class_key or not service_url:
        logger.error("CLASS_API_KEY or KEY_SERVICE_URL is not set")
        raise AIError("AI messages are not set up yet.")

    try:
        response = requests.get(
            service_url.rstrip("/") + "/get_chatgpt_key",
            headers={"x-api-key": class_key},
            timeout=KEY_TIMEOUT_SECONDS,
        )
    except requests.Timeout:
        logger.warning("Key service timed out")
        raise AIError("The AI key service timed out. Try again in a moment.")
    except requests.RequestException:
        logger.exception("Key service request failed")
        raise AIError("We couldn't reach the AI key service.")

    try:
        data = response.json()
    except ValueError:
        logger.error("Key service returned status %s with a non-JSON body", response.status_code)
        raise AIError("The AI key service had a problem.")

    key = data.get("success") if isinstance(data, dict) else None
    if response.status_code == 200 and isinstance(key, str) and key:
        return key

    reason = data.get("error") if isinstance(data, dict) else None
    logger.error("Key service refused the request (status %s): %s", response.status_code, reason)
    raise AIError("The AI key service refused the request. The class key may have expired.")


def request_completion(key, messages):
    body = {
        "model": os.getenv("AI_MODEL", DEFAULT_MODEL),
        "messages": messages,
        "max_completion_tokens": 500,
    }
    try:
        return requests.post(
            OPENAI_URL,
            json=body,
            headers={"Authorization": f"Bearer {key}"},
            timeout=AI_TIMEOUT_SECONDS,
        )
    except requests.Timeout:
        logger.warning("AI request timed out")
        raise AIError("The AI service timed out. Try again in a moment.")
    except requests.RequestException:
        logger.exception("AI request failed")
        raise AIError("We couldn't reach the AI service.")


def build_messages(facts):
    system = (
        "You write short, friendly text messages from a lawn care business to its customers. "
        "Write 2 or 3 sentences. Use only the facts you are given and do not invent details, "
        "prices, or promises. No emojis. Output only the message text."
    )
    lines = [
        f"Customer first name: {facts['first_name']}",
        f"Service: {facts['service_type']}",
        f"Date: {facts['date']}",
        f"Arrival window: {facts['window']}",
    ]
    if facts["addons"]:
        lines.append(f"Extras included: {facts['addons']}")
    lines.append("Write a message confirming the visit and the arrival window.")
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n".join(lines)},
    ]


def generate_message(facts):
    global _cached_key
    messages = build_messages(facts)

    for attempt in (1, 2):
        if _cached_key is None:
            _cached_key = fetch_ai_key()
        response = request_completion(_cached_key, messages)
        if response.status_code == 401 and attempt == 1:
            logger.warning("AI key was rejected, fetching a fresh one")
            _cached_key = None
            continue
        break

    if response.status_code == 429:
        logger.warning("AI rate limit reached")
        raise AIError("The AI service is busy or its limit was reached. Try again later.")
    if response.status_code in (401, 403):
        logger.error("AI key was rejected twice")
        _cached_key = None
        raise AIError("The AI service rejected the class key.")
    if response.status_code != 200:
        logger.error("AI returned status %s: %s", response.status_code, response.text[:300])
        raise AIError("The AI service had a problem.")

    try:
        text = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        logger.error("AI response had an unexpected shape")
        raise AIError("The AI service had a problem.")

    text = (text or "").strip()
    if not text:
        raise AIError("The AI service returned an empty message. Try again.")
    return text
