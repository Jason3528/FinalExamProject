import logging
import os
import re

import requests

OPENAI_URL = "https://api.openai.com/v1/chat/completions"
DEFAULT_MODEL = "gpt-5.4-nano"
KEY_TIMEOUT_SECONDS = 10
AI_TIMEOUT_SECONDS = 30

PROMISE_PATTERN = re.compile(
    r"\b(we'll|we will|we'd|guarantee\w*|promise\w*|ensure\w*|definitely|certainly|rest assured)\b",
    re.IGNORECASE,
)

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


def join_list(items):
    if len(items) <= 1:
        return "".join(items)
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"


def required_sentences(facts):
    sentences = []
    if facts["addons"]:
        sentences.append(f"This includes the {join_list(facts['addons'])} you requested.")
    if facts["overgrown"]:
        sentences.append("Because the lawn is overgrown, an additional overgrown lawn fee applies.")
    sentences.append(f"Our estimated arrival window is {facts['window']}.")
    return sentences


def build_messages(facts, required, strict=False):
    system = (
        "You write short text messages from a lawn care business to a customer, "
        "confirming an upcoming visit.\n"
        "Rules:\n"
        "1. Write 2 to 4 sentences. Plain and friendly. No emojis.\n"
        "2. Start with a greeting using the customer's first name, then say the service "
        "is scheduled for the given date.\n"
        "3. Include every line under REQUIRED SENTENCES exactly as written, word for word, "
        "in the order given.\n"
        "4. Use only the facts provided. Add nothing else about the work, prices, results, or quality.\n"
        "5. Never make promises or guarantees. Do not use the words 'we will', \"we'll\", "
        "'guarantee', 'promise', 'ensure', or 'definitely'. Arrival times are estimates.\n"
        "6. Output only the message text."
    )
    user = (
        f"Customer first name: {facts['first_name']}\n"
        f"Service: {facts['service_type']}\n"
        f"Date: {facts['date']}\n"
        "REQUIRED SENTENCES:\n" + "\n".join(required)
    )
    if strict:
        user += (
            "\nYour previous draft broke the rules. Copy the required sentences exactly "
            "and avoid every banned word."
        )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def request_text(messages):
    global _cached_key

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


def draft_is_acceptable(text, required):
    if PROMISE_PATTERN.search(text.replace("\u2019", "'")):
        return False
    return all(sentence in text for sentence in required)


def fallback_message(facts, required):
    opening = f"Hi {facts['first_name']}, your {facts['service_type']} is scheduled for {facts['date']}."
    return " ".join([opening] + required)


def generate_message(facts):
    required = required_sentences(facts)

    for attempt in (1, 2):
        text = request_text(build_messages(facts, required, strict=attempt == 2))
        if draft_is_acceptable(text, required):
            return text
        logger.warning("AI draft failed the wording check (attempt %s)", attempt)

    return fallback_message(facts, required)
