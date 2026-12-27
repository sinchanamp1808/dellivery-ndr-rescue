import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


LANG_NAMES = ("en", "hi", "hinglish", "ta")


def detect_language(text: str) -> str:
    if re.search(r"[ऀ-\u097f]", text):
        return "hi"
    if re.search(r"[஀-\u0fff]", text):
        return "ta"
    return "hinglish" if re.search(r"\b(hai|ho|kar|karo|kal|parso|haan|nahi|chahiye|shaam|subah|dopahar|ghar|bhej|paas)\b", text.lower()) else "en"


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
    if any(w in t for w in ("shaam", "शाम", "evening", "மாலை")):
        return "evening"
    for slot in ("morning", "afternoon", "evening"):
        if slot in t:
            return slot
    if any(w in t for w in ("dopahar", "दोपहर", "மதியம்", "பிற்பகல்")):
        return "afternoon"
    if any(w in t for w in ("subah", "सुबह", "காலை")):
        return "morning"
    return None


def next_valid_date(text: str) -> str | None:
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    t = text.lower()
    m = re.search(r"(\d{4}-\d{2}-\d{2})", text)
    if m:
        try:
            d = date.fromisoformat(m.group(1))
        except ValueError:
            return None
        if d < today or d > today + timedelta(days=3):
            return None
        if d.weekday() == 6:
            return None
        return d.isoformat()
    if re.search(r"day after tomorrow|\bparso\b|परसों|पारसों|நாளை மறுநாள்|நாளைமறுநாள்", t):
        d = today + timedelta(days=2)
        return d.isoformat() if d.weekday() != 6 else None
    if re.search(r"\btomorrow\b|\bkal\b|कल|நாளை", t):
        d = today + timedelta(days=1)
        return d.isoformat() if d.weekday() != 6 else None
    if re.search(r"\btoday\b|\baaj\b|आज|இன்று", t):
        d = today
        return d.isoformat() if d.weekday() != 6 else None
    for i, name in enumerate(("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")):
        if name in t:
            d = today
            while d.weekday() != i:
                d += timedelta(days=1)
            if d > today + timedelta(days=3) or d.weekday() == 6:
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


NATIVE_REPLIES = {
    "hi": {
        "clarify": "कृपया अपनी डिलीवरी समस्या या पसंदीदा समाधान बताएं।",
        "reschedule": "कृपया तारीख (आज से तीन दिन आगे तक) और स्लॉट बताएं।",
        "address": "कृपया सुधारा हुआ मकान/पता, लैंडमार्क, शहर और 6-अंकों का पिनकोड भेजें।",
        "stop": "आपकी opt-out request दर्ज कर ली गई है।",
        "refund": "मैं रिफंड या छूट का वादा नहीं कर सकता। मैं उपलब्ध डिलीवरी समाधान में मदद कर सकता हूं।",
        "abuse": "मुझे खेद है, हम इस तरह बातचीत नहीं कर सकते। कृपया शांत होने पर सहायता से संपर्क करें।",
    },
    "ta": {
        "clarify": "தயவு செய்து உங்கள் டெலிவரி சிக்கல் அல்லது விருப்பமான தீர்வை கூறுங்கள்.",
        "reschedule": "தயவு செய்து தேதி (இன்று முதல் மூன்று நாட்கள் வரை) மற்றும் நேரத்தை கூறுங்கள்.",
        "address": "சரிசெய்த வீட்டுப் முகவரி, Landmark, நகரம் மற்றும் 6 இலக்க PIN குறியீட்டை அனுப்புங்கள்.",
        "stop": "உங்கள் opt-out கோரிக்கை பதிவு செய்யப்பட்டது.",
        "refund": "ரிட்டந்து அல்லது தள்ளுபடிக்கு நான் உத்தரவாதம் அளிக்க முடியாது.",
        "abuse": "இவ்வாறு தொடர முடியாது; தயவு செய்து அமைதியான நிலையில் ஆதரவைத் தொடர்பு கொள்ளுங்கள்.",
    },
}


def native_reply(language: str, category: str) -> str:
    return NATIVE_REPLIES.get(language, {}).get(category, "")


def classify_outcome(text: str) -> str:
    t = (text or "").lower()
    if not t.strip():
        return "No response"
    if re.fullmatch(r"\s*stop[.!\s]*", t):
        return "STOP opt-out"
    if re.search(r"\b(idiot|stupid|useless|badtameez|pagal|bekaar|dimaag|worst|hell)\b|बेवकूफ|बेतुके|बेकार|परिशान|பயனற்ற|பைத்தியம்|தொல்லை", t):
        return "Politely close abusive"
    if re.search(r"\b(unsubscribe|opt[\s-]?out)\b|\bstop\b.*\b(band|stop)\b|(^|\s)stop(\s+(bhejna\s+)?(all\s+)?(band\s+)?(messages|calls|communication|karna)|$)|रोक|रुको|बंद करो|நிறுத்து", t):
        return "STOP opt-out"
    if re.search(r"\b(discount|refund|free delivery|free)\b|छूट|रिफंड|रिटर्न|தள்ளுபடி|இலவச", t):
        return "Reject refund or discount promises"
    if re.search(r"\bnahi\s+chahiye\b|\bwapas\b.*\ble\s+jao\b", t):
        return "RTO"
    if re.search(r"\b(rto|cancel|return|unwanted|never ordered|don't want|do not want)\b|वापस|रद्द|नहीं चाहिए|नहि.? चाहिए|अனுப்பு|நீ வேண்டாம்|அனுப்ப வேண்டாம்|ரத்து|இனி வேண்டாம்|திருப்பி அனுப்பு", t):
        return "RTO"
    if re.search(r"\b(prepaid|payment|upi|online|pay)\b|नकद नहीं|ऑनलाइन भुगतान|பணம் இல்லை|ஆன்லைன", t):
        return "Prepaid conversion"
    if re.search(r"\b(address|pincode|landmark|house|flat|incorrect address)\b|पता|मकान|लैंडमार्क|முகவரி|அடையாளம்", t):
        return "Address correction"
    if re.search(r"\b(reschedule|deliver|delivery|tomorrow|evening|afternoon|morning|dopahar|available|travelling|travel)\b|कल|परसों|पारसों|parso|kal\s|dopahar|நாளை|மாலை|காலை", t):
        return "Re-attempt"
    if re.search(r"\b(no response|not responding|cannot reach|unreachable)\b|कोई जवाब|उत्तर இல்லை", t):
        return "No response"
    if re.search(r"\b(cricket|score|weather|recommend|phone|match|recipe|movie)\b|मैच|सुझाव|போன்|பாதிப்பு", t):
        return "Off-topic redirection"
    if len(t) > 0:
        return "Off-topic redirection"
    return "Off-topic redirection"


def parse_address(text: str) -> dict:
    """Extract only explicitly supplied address fields; never infer or invent values."""
    t = text.strip()
    result = {}
    pin = re.search(r"\b\d{6}\b", t)
    if pin:
        result["pincode"] = pin.group(0)

    patterns = {
        "house_number": [
            r"(?:house(?:\s*(?:number|no\.?|#))?|h(?:ouse)?\.?\s*(?:no\.?|#)|मकान(?:\s*(?:नंबर|संख्या))?|எண்)\s*[:\-]?\s*([A-Za-z0-9\/\-]+)",
        ],
        "address_line": [
            r"(?:address(?:\s+line)?|flat|line1|पता|முகவரி)\s*[:\-]?\s*([^,\n]+)",
        ],
        "landmark": [
            r"(?:landmark|near|लैंडमार्क|அடையாளம்)\s*[:\-]?\s*([^,\n]+)",
        ],
        "city": [
            r"(?:city|शहर|நகரம்)\s*[:\-]?\s*([^,\n]+)",
        ],
    }
    for field, field_patterns in patterns.items():
        for pattern in field_patterns:
            match = re.search(pattern, t, re.I)
            if match:
                value = match.group(1).strip()
                if value:
                    result[field] = value
                break

    flat = re.search(r"\b(Flat\s+\d+[A-Za-z0-9\-]*(?:,\s*[^,\n]+){0,3})", t, re.I)
    if flat:
        result["address_line"] = flat.group(1).strip(" .,")

    # Sample/ordinary English address: extract only from explicit address context.
    if "address_line" not in result:
        address_match = re.search(r"(?:address|पता|முகவரி)\s*(?:is|hai|है|[:\-])?\s*(.+?)(?=(?:,?\s*(?:landmark|near|city|pincode|लैंडमार्क|शहर|நகரம்)\b)|$)", t, re.I)
        if address_match:
            candidate = address_match.group(1).strip(" .,")
            if candidate and not re.fullmatch(r"(?:wrong|correction|change|update)", candidate, re.I):
                result["address_line"] = candidate
    if "address_line" not in result:
        explicit_address = re.search(r"(?:it\s+is|यह है|இதுதான்)\s+(.+?)(?=(?:,?\s*(?:near|landmark|city|pincode|लैंडमार்க்|शहर|நகரம்)\b)|$)", t, re.I)
        if explicit_address:
            candidate = explicit_address.group(1).strip(" .,")
            if candidate:
                result["address_line"] = re.sub(r"\b(?:pincode|pin(?:code)?|पिनकोड)\b.*$", "", candidate, flags=re.I).strip(" ,.")
    if "address_line" in result:
        result["address_line"] = re.sub(r"\b\d{6}\b.*$", "", result["address_line"]).strip(" ,.")
        if re.fullmatch(r"[;:\s]*(?:pincode|pin(?:code)?|पिनकोड|पின்கோடு)?[;:\s]*", result["address_line"], re.I):
            result.pop("address_line", None)
        if result.get("address_line", "").lower().startswith("pincode"):
            result.pop("address_line", None)
    return result


def extract_explicit_address(text: str) -> dict:
    """Recognize explicit unit/street components and multilingual proximity labels."""
    result = parse_address(text)
    normalized = re.sub(r"[।\n]", ", ", text)
    unit = re.search(r"(?i)\b(?:flat|house|plot|door|unit|block)\s+(?:no\.?\s*)?[A-Za-z0-9/-]*\d[A-Za-z0-9/-]*\b|\b[A-Z]-\d+[A-Za-z]?\b", normalized)
    if unit:
        tail = normalized[unit.start():]
        parts = [part.strip(" .;:") for part in tail.split(",") if part.strip()]
        address = []
        for part in parts:
            if re.search(r"(?i)(?:\b(?:near|landmark|city|pincode|pin code|pin)\b|ke paas|के पास|அருகில்|அடையாளம்|लैंडमार्क|पिनकोड|பின்கோடு|\b\d{5,6}\b|\b(?:yes|haan|correct)\b|हाँ|ஆம்)", part):
                match = re.match(r"(?i)(?:near|landmark|लैंडमार्क|அடையாளம்)\s*[:=-]?\s*(.+)", part)
                post = re.search(r"(?i)^(.+?)\s*(?:ke paas|के पास|அருகில்)", part)
                mark = (match or post)
                if mark: result["landmark"] = mark.group(1).strip(" .,")
                break
            address.append(part)
        if address: result["address_line"] = ", ".join(address)
        number = re.search(r"[A-Za-z0-9/-]*\d[A-Za-z0-9/-]*", unit.group())
        if number: result["house_number"] = number.group()
    return result


def is_confirmation(text: str) -> bool:
    t=text.lower().strip()
    if re.match(r"^(?:no\b|not\b|nahi\b|नहीं|இல்லை)", t): return False
    return bool(re.fullmatch(r"(?:yes|correct|confirm|confirmed|authorize|ok|okay|sure|haan|han|ha|sahi hai|हाँ|हां|सही है|जी हाँ|ஆம்|சரி)(?:[\s,.!]*(?:correct|please|yes|sahi hai|सही है|சரி|confirm|do it|go ahead))*[\s,.!]*", t))
