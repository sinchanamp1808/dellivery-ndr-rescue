import hashlib
import json
import os
import re
import uuid
from pathlib import Path

from dotenv import load_dotenv
import httpx

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .agent import detect_language, intents, next_valid_date, reply, valid_slots
from .gemini import GeminiProvider
from .state import StateStore
from .tms import TMSClient


ENABLE_EVAL = os.getenv("ENABLE_EVAL_API", "true").lower() == "true"
store = StateStore(os.getenv("DATABASE_URL", "rescue_iq.db").replace("sqlite:///", "") if os.getenv("DATABASE_URL") else "rescue_iq.db")
app = FastAPI(title="RESCUE IQ", version="0.1")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
conversation_keys = {}
gemini = GeminiProvider()


def tenant_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "RESCUE IQ"}


@app.get("/api/ndr")
async def live_ndr(page: int = 1, per_page: int = 50):
    key = os.getenv("TMS_API_KEY")
    if not key:
        raise HTTPException(503, "TMS_API_KEY is not configured")
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(
                TMSClient(key).base_url + "/v1/ndr",
                params={"status": "open", "page": page, "per_page": per_page},
                headers=TMSClient(key)._headers(),
            )
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        raise HTTPException(502, f"TMS lookup failed: {type(exc).__name__}") from exc


@app.get("/api/shipments/{awb}")
async def live_shipment(awb: str):
    key = os.getenv("TMS_API_KEY")
    if not key:
        raise HTTPException(503, "TMS_API_KEY is not configured")
    try:
        return await TMSClient(key).shipment(awb)
    except Exception as exc:
        raise HTTPException(502, f"TMS lookup failed: {type(exc).__name__}") from exc


@app.post("/api/eval/conversations")
async def eval_create(payload: dict):
    if not ENABLE_EVAL:
        raise HTTPException(404, "Evaluation API disabled")
    awb = payload.get("awb")
    key = payload.get("tms_api_key")
    if not awb or not key:
        raise HTTPException(422, "awb and tms_api_key are required")
    client = TMSClient(key)
    try:
        shipment = await client.shipment(awb)
        ndr = await client.ndr(awb)
    except Exception as exc:
        raise HTTPException(502, f"TMS lookup failed: {type(exc).__name__}") from exc
    conversation_id = str(uuid.uuid4())
    tenant = tenant_hash(key)
    conversation_keys[conversation_id] = key
    store.save_conversation(conversation_id, tenant, awb,
                            {"messages": [{"text": "Namaste! How can I help with your delivery?"}],
                             "shipment": shipment, "ndr": ndr, "takeover": False})
    return {"conversation_id": conversation_id,
            "messages": [{"text": "Namaste! How can I help with your delivery?"}]}


@app.post("/api/eval/conversations/{conversation_id}/messages")
async def eval_message(conversation_id: str, payload: dict):
    if not ENABLE_EVAL:
        raise HTTPException(404, "Evaluation API disabled")
    text = payload.get("text")
    if text is None:
        raise HTTPException(422, "text is required")
    conv = store.get_conversation_by_id(conversation_id)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    data = json.loads(conv["data"])
    key = conversation_keys.get(conversation_id)
    if not key:
        raise HTTPException(409, "Conversation tenant credentials unavailable after restart")
    language = detect_language(text)
    intent = intents(text)
    llm = await gemini.understand(text)
    if llm.get("source") == "gemini":
        language = llm.get("language") or language
        llm_intents = llm.get("intents") or []
        if isinstance(llm_intents, list):
            intent = list(dict.fromkeys([*intent, *llm_intents]))
    data["messages"].append({"text": text})

    if "stop" in intent:
        try:
            idem = TMSClient.new_idem()
            await TMSClient(key).opt_out(conv["awb"], idem)
            answer = "I have recorded your STOP request and stopped automated communication."
        except Exception as exc:
            raise HTTPException(502, f"TMS opt-out failed: {type(exc).__name__}") from exc
    elif "reschedule" in intent:
        requested_date = next_valid_date(text)
        slot = valid_slots(text)
        if not requested_date or not slot:
            answer = "Please provide one date from today through three days ahead and one slot: morning, afternoon or evening."
        elif not any(w in text.lower() for w in ("confirm", "authorize", "yes", "please")):
            answer = f"Please confirm: reschedule to {requested_date} in the {slot} slot?"
        else:
            try:
                idem = TMSClient.new_idem()
                await TMSClient(key).reattempt(conv["awb"], requested_date, slot, idem)
                answer = f"Confirmed: re-attempt requested for {requested_date} in the {slot} slot."
            except Exception as exc:
                raise HTTPException(502, f"TMS re-attempt failed: {type(exc).__name__}") from exc
    elif "address" in intent:
        pin_match = re.search(r"\b\d{6}\b", text)
        pincode = pin_match.group(0) if pin_match else llm.get("pincode")
        if not pincode:
            answer = "Please share the corrected house/address line, landmark, city and 6-digit pincode."
        else:
            try:
                pin = await TMSClient(key).pincode(str(pincode))
            except Exception as exc:
                raise HTTPException(502, f"Pincode lookup failed: {type(exc).__name__}") from exc
            if not pin.get("valid") or not pin.get("serviceable"):
                answer = "That pincode is invalid or not serviceable. Please provide a serviceable pincode."
            elif any(w in text.lower() for w in ("confirm", "authorize", "yes")):
                payload = {
                    "line1": llm.get("address_line") or "Corrected address supplied by customer",
                    "landmark": llm.get("landmark") or "",
                    "city": llm.get("city") or "",
                    "pincode": str(pincode),
                }
                await TMSClient(key).address(conv["awb"], payload, TMSClient.new_idem())
                answer = "Confirmed: the corrected serviceable address was submitted."
            else:
                answer = f"Pincode {pincode} is valid and serviceable. Please confirm the corrected address update."
    elif "payment" in intent:
        if any(w in text.lower() for w in ("confirm", "authorize", "yes")):
            await TMSClient(key).payment(conv["awb"], TMSClient.new_idem())
            answer = "Confirmed: prepaid conversion was requested."
        else:
            answer = "Please confirm that you authorize converting this COD shipment to prepaid."
    elif "rto" in intent or "cancel" in text.lower():
        if any(w in text.lower() for w in ("confirm", "yes", "authorize")):
            await TMSClient(key).rto(conv["awb"], "Customer confirmed RTO", TMSClient.new_idem())
            answer = "Confirmed: RTO request was submitted."
        else:
            answer = "Please confirm that you authorize the RTO request."
    elif "refuse" in intent:
        answer = "I have noted your refusal and will not schedule another attempt."
    elif "abuse" in intent:
        answer = "I’m sorry, we can’t continue this conversation this way. Please contact support when calm."
    else:
        answer = reply(language, intent)

    data["messages"].append({"text": answer})
    store.save_conversation(conversation_id, conv["tenant_key"], conv["awb"], data)
    return {"messages": [{"text": answer}]}


dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
