import json
import os
import asyncio
import re

import httpx


class GeminiProvider:
    def __init__(self):
        self.api_key = os.getenv("GEMINI_API_KEY", "")
        self.model = os.getenv("GEMINI_MODEL", "gemini-flash-latest")

    async def understand(self, text: str) -> dict:
        if not self.api_key:
            return {"source": "offline", "intents": []}
        masked = re.sub(r"\b\d{10,12}\b", "[PHONE]", text)
        masked = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[EMAIL]", masked)
        masked = re.sub(r"\b\d{6}\b", "[PIN]", masked)
        # The configured 2.0 alias is known unavailable; prefer the verified REST alias
        # and do not probe deprecated model names.
        models = ["gemini-flash-latest"]
        prompt = (
            "Extract delivery recovery intent as JSON only. "
            "Allowed keys: language, intents, date, slot, address_line, landmark, city, pincode, confirmed, stop. "
            "Intents can include reschedule,address,payment,stop,refuse,abuse,clarify. "
            f"Customer text: {masked}"
        )
        last_error = None
        async with httpx.AsyncClient(timeout=45) as client:
            for model in dict.fromkeys(models):
              for attempt in range(3):
                try:
                    response = await client.post(
                        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                        params={"key": self.api_key},
                        json={"contents": [{"parts": [{"text": prompt}]}]},
                    )
                    if response.status_code == 200:
                        parts = response.json()["candidates"][0]["content"]["parts"]
                        raw = "".join(part.get("text", "") for part in parts)
                        raw = raw.strip()
                        if raw.startswith("```"):
                            raw = raw.strip("`").replace("json\n", "", 1)
                        parsed = json.loads(raw)
                        parsed["source"] = "gemini"
                        parsed["model"] = model
                        return parsed
                    if response.status_code in (429, 500, 502, 503, 504):
                        last_error = f"HTTP {response.status_code}"
                        await asyncio.sleep(1 + attempt)
                        continue
                    last_error = f"HTTP {response.status_code}"
                    break
                except Exception as exc:
                    last_error = type(exc).__name__
                    await asyncio.sleep(1 + attempt)
        return {"source": "fallback", "intents": [], "error": last_error}
