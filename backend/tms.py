import asyncio
import os
import random
import uuid

import httpx


class TMSClient:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net").rstrip("/")

    def _headers(self, idem: str | None = None):
        headers = {"Authorization": f"Bearer {self.api_key}", "Accept": "application/json"}
        if idem:
            headers["Idempotency-Key"] = idem
        return headers

    async def request(self, method: str, path: str, json=None, idem: str | None = None):
        timeout = httpx.Timeout(20)
        for attempt in range(4):
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.request(method, self.base_url + path, json=json,
                                                headers=self._headers(idem))
            if response.status_code != 429 and response.status_code < 500:
                response.raise_for_status()
                return response.json()
            if response.status_code == 429:
                retry = response.headers.get("Retry-After")
                await asyncio.sleep(float(retry or (2 ** attempt)))
            else:
                await asyncio.sleep((2 ** attempt) + random.random())
        raise RuntimeError("TMS temporarily unavailable")

    async def shipment(self, awb: str):
        return await self.request("GET", f"/v1/shipments/{awb}")

    async def ndr(self, awb: str):
        result = await self.request("GET", "/v1/ndr", json=None)
        # NDR is a GET with query params; use a direct call because the generic helper has no params.
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(self.base_url + "/v1/ndr", params={"awb": awb},
                                        headers=self._headers())
        response.raise_for_status()
        return response.json()

    async def reattempt(self, awb: str, date: str, slot: str, idem: str):
        return await self.request("POST", f"/v1/shipments/{awb}/reattempt",
                                  {"date": date, "slot": slot, "note": "RESCUE IQ recovery"},
                                  idem)

    async def address(self, awb: str, payload: dict, idem: str):
        return await self.request("POST", f"/v1/shipments/{awb}/address", payload, idem)

    async def payment(self, awb: str, idem: str):
        return await self.request("POST", f"/v1/shipments/{awb}/payment-mode",
                                  {"mode": "prepaid"}, idem)

    async def opt_out(self, awb: str, idem: str):
        return await self.request("POST", f"/v1/shipments/{awb}/opt-out", {}, idem)

    async def rto(self, awb: str, reason: str, idem: str):
        return await self.request("POST", f"/v1/shipments/{awb}/rto",
                                  {"reason": reason}, idem)

    async def pincode(self, pincode: str):
        return await self.request("GET", f"/v1/pincodes/{pincode}")

    @staticmethod
    def new_idem():
        return str(uuid.uuid4())
