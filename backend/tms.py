import asyncio
import random
import time
import uuid
from collections import defaultdict, deque

import httpx


class TMSClient:
    _windows = defaultdict(deque)
    _locks = defaultdict(asyncio.Lock)

    def __init__(self, api_key: str, base_url: str = None):
        self.api_key = api_key
        self.base_url = (base_url or __import__("os").getenv(
            "TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net")).rstrip("/")

    def _headers(self, idem: str | None = None):
        headers = {"Authorization": f"Bearer {self.api_key}", "Accept": "application/json"}
        if idem:
            headers["Idempotency-Key"] = idem
        return headers

    async def _rate_limit(self):
        while True:
            async with self._locks[self.api_key]:
                now = time.monotonic()
                window = self._windows[self.api_key]
                while window and now - window[0] >= 60:
                    window.popleft()
                if len(window) < 30:
                    window.append(now)
                    return
                delay = max(0.05, 60 - (now - window[0]) + 0.05)
            await asyncio.sleep(delay)

    async def request(self, method: str, path: str, json=None, idem: str | None = None,
                      params=None, reconcile=None):
        for attempt in range(4):
            await self._rate_limit()
            try:
                async with httpx.AsyncClient(timeout=20) as client:
                    response = await client.request(method, self.base_url + path, json=json,
                                                    params=params, headers=self._headers(idem))
            except (httpx.TimeoutException, httpx.TransportError):
                if idem and reconcile:
                    reconciled = await reconcile()
                    if reconciled:
                        return reconciled
                if attempt == 3:
                    raise
                await asyncio.sleep((2 ** attempt) + random.random())
                continue
            if response.status_code == 429:
                retry = response.headers.get("Retry-After")
                try:
                    delay = float(retry or (2 ** attempt))
                except ValueError:
                    delay = 2 ** attempt
                await asyncio.sleep(max(0, delay))
                continue
            if 500 <= response.status_code < 600:
                if attempt == 3:
                    response.raise_for_status()
                await asyncio.sleep((2 ** attempt) + random.random())
                continue
            response.raise_for_status()
            return response.json()
        raise RuntimeError("TMS temporarily unavailable")

    async def ndr_page(self, page=1, per_page=50, status="open"):
        return await self.request("GET", "/v1/ndr", params={"status":status,"page":page,"per_page":per_page})

    async def create_ndr(self, reason_code, language, customer_name="Demo customer"):
        return await self.request("POST", "/v1/sandbox/ndr", {"reason_code":reason_code,"language":language,"customer_name":customer_name})

    async def ndr_pages(self, status: str = "open", per_page: int = 50):
        page = 1
        rows = []
        while True:
            body = await self.request("GET", "/v1/ndr", params={"status": status, "page": page,
                                                                "per_page": per_page})
            rows.extend(body.get("data", []))
            next_page = body.get("next_page")
            if not next_page:
                break
            page = next_page
        return {"data": rows, "total": body.get("total", len(rows))}

    async def ndr(self, awb: str):
        body = await self.request("GET", "/v1/ndr", params={"awb": awb})
        data = body.get("data", body)
        if isinstance(data, list):
            for row in data:
                if row.get("awb") == awb:
                    return row
            return body
        return data

    async def shipment(self, awb: str):
        return await self.request("GET", f"/v1/shipments/{awb}")

    async def reattempt(self, awb: str, date: str, slot: str, idem: str):
        payload = {"date": date, "slot": slot, "note": "RESCUE IQ recovery"}
        return await self.request("POST", f"/v1/shipments/{awb}/reattempt", payload, idem)

    async def address(self, awb: str, payload: dict, idem: str):
        return await self.request("POST", f"/v1/shipments/{awb}/address", payload, idem)

    async def payment(self, awb: str, idem: str):
        return await self.request("POST", f"/v1/shipments/{awb}/payment-mode",
                                  {"mode": "prepaid"}, idem)

    async def opt_out(self, awb: str, idem: str):
        return await self.request("POST", f"/v1/shipments/{awb}/opt-out", {}, idem)

    async def rto(self, awb: str, reason: str, idem: str):
        return await self.request("POST", f"/v1/shipments/{awb}/rto", {"reason": reason}, idem)

    async def pincode(self, pincode: str):
        return await self.request("GET", f"/v1/pincodes/{pincode}")

    @staticmethod
    def new_idem():
        return str(uuid.uuid4())
