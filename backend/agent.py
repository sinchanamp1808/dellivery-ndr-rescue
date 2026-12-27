import re
from datetime import date, timedelta


LANG_NAMES = ("en", "hi", "hinglish", "ta")


def detect_language(text: str) -> str:
    if re.search(r"[ऀ-\u097f]", text):
        return "hi"
    if re.search(r"[஀-\u0fff]", text):
        return "ta"
    return "hinglish" if re.search(r"\b(please|hai|ho|kar|karo|delivery)\b", text.lower()) else "en"


def intents(text: str) -> list[str]:
    t = text.lower()
    found = []
    if any(w in t for w in ("reschedule", "again", "dobara", "புதிய", "schedule")):
        found.append("reschedule")
    if any(w in t for w in ("address", "pincode", "landmark", "house", "முகவரி", "पता")):
        found.append("address")
    if any(w in t for w in ("stop", "unsubscribe", "opt out", "रोक", "நிறுத்த")):
        found.append("stop")
    if any(w in t for w in ("prepaid", "payment", "pay")):
        found.append("payment")
    if any(w in t for w in ("cancel", "rto", "refund", "नहीं चाहिए")):
        found.append("refuse")
    if any(w in t for w in ("abuse", "idiot", "stupid", "badtameez")):
        found.append("abuse")
    return found or ["clarify"]


def valid_slots(text: str) -> str | None:
    t = text.lower()
    for slot in ("morning", "afternoon", "evening"):
        if slot in t:
            return slot
    return None


def next_valid_date(text: str) -> str | None:
    m = re.search(r"(\d{4}-\d{2}-\d{2})", text)
    if m:
        d = date.fromisoformat(m.group(1))
        if d < date.today() or d > date.today() + timedelta(days=3):
            return None
        if d.weekday() == 6:
            return None
        return d.isoformat()
    return None


def reply(language: str, intent: list[str]) -> str:
    if "stop" in intent:
        return "आपकी communication opt-out request दर्ज होगी।" if language == "hi" else "Your opt-out request will be recorded."
    if "abuse" in intent:
        return "I’m sorry, we can’t continue this conversation this way. Please contact support when calm."
    if "reschedule" in intent:
        return "Which date (today to three days ahead) and slot (morning, afternoon or evening) should I use?"
    if "address" in intent:
        return "Please share corrected house/address line, landmark, city and 6-digit pincode."
    if "payment" in intent:
        return "I can help convert this COD shipment to prepaid. Please confirm you authorize the payment-mode change."
    if "refuse" in intent:
        return "I have noted your refusal. I will not schedule another attempt."
    return "Please describe your delivery issue or preferred recovery action."
