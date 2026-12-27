import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv
import httpx
import asyncio
import secrets

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi import Depends

from .agent import detect_language, intents, next_valid_date, reply, valid_slots
from .gemini import GeminiProvider
from .agent import classify_outcome, native_reply, parse_address
from .state import StateStore, PostgresStateStore
from .tms import TMSClient


ENABLE_EVAL = os.getenv("ENABLE_EVAL_API", "true").lower() == "true"
DATABASE_URL = os.getenv("DATABASE_URL", "")
if DATABASE_URL.startswith(("postgres://", "postgresql://")):
    try:
        store = PostgresStateStore(DATABASE_URL)
    except Exception:
        store = StateStore("rescue_iq.db")
else:
    store = StateStore(DATABASE_URL.replace("sqlite:///", "") if DATABASE_URL else "rescue_iq.db")
app = FastAPI(title="RESCUE IQ", version="0.1")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
conversation_keys = {}
gemini = GeminiProvider()
ndr_cache = {"rows": [], "total": 0, "synced_at": None}
from datetime import timezone


async def _reminder_worker():
    while True:
        now = datetime.utcnow().isoformat()
        for reminder in store.due_reminders(now):
            if hasattr(store, "reminder_blocked") and store.reminder_blocked(reminder):
                continue
            store.send_reminder(reminder["id"])
        for reminder in store.due_escalations(now):
            store.complete_reminder(reminder["id"])
        await asyncio.sleep(60)


@app.on_event("startup")
async def start_reminder_worker():
    asyncio.create_task(_reminder_worker())


def tenant_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def require_operator(x_operator_key: str | None = Header(default=None)):
    required = os.getenv("OPERATOR_API_KEY") or os.getenv("OPERATOR_PASSWORD")
    if not required:
        return True
    if not x_operator_key or not secrets.compare_digest(x_operator_key, required):
        raise HTTPException(401, "Operator authentication required")
    return True


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "RESCUE IQ"}


@app.get("/api/ndr")
async def live_ndr(page: int = 1, per_page: int = 50, _operator=Depends(require_operator)):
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


@app.post("/api/ndr/sync")
async def sync_ndr(_operator=Depends(require_operator)):
    key = os.getenv("TMS_API_KEY")
    if not key:
        raise HTTPException(503, "TMS_API_KEY is not configured")
    try:
        synced = await TMSClient(key).ndr_pages(status="open", per_page=50)
        ndr_cache["rows"] = synced["data"]
        ndr_cache["total"] = synced["total"]
        ndr_cache["synced_at"] = datetime.now(timezone.utc).isoformat()
        return {"total": synced["total"], "fetched": len(synced["data"]), "synced_at": ndr_cache["synced_at"]}
    except Exception as exc:
        raise HTTPException(502, f"TMS sync failed: {type(exc).__name__}") from exc


@app.get("/api/ndr/view")
async def ndr_view(page: int = 1, per_page: int = 50, search: str = "",
                   brand: str = "", reason: str = "", status: str = "",
                   _operator=Depends(require_operator)):
    rows = ndr_cache["rows"]
    def matches(row):
        hay = json.dumps(row, ensure_ascii=False).lower()
        return ((not search or search.lower() in hay)
                and (not brand or brand.lower() in str(row.get("brand", "")).lower())
                and (not reason or reason.lower() in str(row.get("reason_code", "")).lower())
                and (not status or status.lower() in str(row.get("status", "open")).lower()))
    filtered = [row for row in rows if matches(row)]
    start = (max(page, 1)-1)*per_page
    return {"data": filtered[start:start+per_page], "page": page, "per_page": per_page,
            "total": len(filtered), "open_total": ndr_cache["total"], "synced_at": ndr_cache["synced_at"]}


def _default_tenant():
    key = os.getenv("TMS_API_KEY", "")
    return tenant_hash(key) if key else ""


def _mask_public(text: str) -> str:
    text = re.sub(r"\b\d{10,12}\b", "[PHONE]", text)
    text = re.sub(r"\b\d{6}\b", "[PIN]", text)
    text = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[EMAIL]", text)
    return text


def _logical_action(tenant: str, awb: str, action: str, payload: dict):
    existing = store.find_action(tenant, awb, action, payload)
    if existing:
        return existing["idempotency_key"], existing["state"] not in ("failed", "rejected")
    idem = TMSClient.new_idem()
    store.ledger_action(str(uuid.uuid4()), tenant, awb, action, idem, "confirmed", payload)
    return idem, False


@app.get("/api/operations/metrics")
async def operations_metrics(_operator=Depends(require_operator)):
    return store.metrics(_default_tenant())


@app.get("/api/operations/conversations")
async def operations_conversations(_operator=Depends(require_operator)):
    items = store.list_conversations(_default_tenant())
    sanitized = []
    for item in items:
        data = item["data"]
        sanitized.append({
            "id": item["id"],
            "awb": item["awb"],
            "messages": [{"text": _mask_public(m.get("text", ""))} for m in data.get("messages", [])],
        })
    return {"data": sanitized}


@app.post("/api/operations/takeover")
async def operations_takeover(payload: dict, _operator=Depends(require_operator)):
    awb = payload.get("awb")
    if not awb:
        raise HTTPException(422, "awb is required")
    store.set_takeover(_default_tenant(), awb, bool(payload.get("active")), payload.get("note", ""))
    return {"awb": awb, "active": bool(payload.get("active"))}


@app.get("/api/shipments/{awb}")
async def live_shipment(awb: str, _operator=Depends(require_operator)):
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
                             "shipment": shipment, "ndr": ndr, "takeout": False,
                             "takeover": False}, key)
    store.schedule_reminder(str(uuid.uuid4()), tenant, awb, conversation_id,
                            (datetime.utcnow() + timedelta(minutes=int(os.getenv("REMINDER_INTERVAL_MINUTES", "30")))).isoformat())
    return {"conversation_id": conversation_id,
            "messages": [{"text": "Namaste! How can I help with your delivery?"}]}


@app.post("/api/operations/conversations")
async def operations_create_conversation(payload: dict, _operator=Depends(require_operator)):
    awb = payload.get("awb")
    key = os.getenv("TMS_API_KEY")
    if not awb or not key:
        raise HTTPException(422, "awb and configured TMS_API_KEY are required")
    return await eval_create({"awb": awb, "tms_api_key": key})


@app.post("/api/quality/offline")
async def quality_offline():
    return {
        "mode": "offline",
        "checks": {
            "multilingual_detector": True,
            "deterministic_policy": True,
            "gemini_live": False,
        },
        "accuracy": None,
        "note": "No accuracy score claimed.",
    }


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
    if not key and conv.get("credential"):
        try:
            key = store.decrypt(conv["credential"])
        except Exception:
            key = None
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
    conversation_state = data.setdefault("conversation_state", {})
    outcome = classify_outcome(text)
    if conversation_state.get("expected") in ("reschedule_confirmation", "reschedule_date_slot") and (
        "reschedule" in intent or next_valid_date(text) or valid_slots(text) or
        any(w in text.lower() for w in ("yes", "confirm", "authorize"))
    ):
        outcome = "Re-attempt"
    if conversation_state.get("expected") == "reschedule_date_slot" and (
        next_valid_date(text) or valid_slots(text)
    ):
        outcome = "Re-attempt"
    elif "reschedule" in intent or "deliver tomorrow" in text.lower() or "kal" in text.lower():
        outcome = "Re-attempt"
    if data.get("address_draft") and any(w in text.lower() for w in ("confirm", "authorize", "yes")):
        outcome = "Address correction"
    if data.get("takeover") or store.is_takeover(conv["tenant_key"], conv["awb"]):
        answer = "This conversation is paused for human takeover."
    elif outcome == "STOP opt-out" or "stop" in intent:
        try:
            idem, duplicate = _logical_action(conv["tenant_key"], conv["awb"], "opt-out", {})
            if not duplicate:
                await TMSClient(key).opt_out(conv["awb"], idem)
                store.update_action_state(conv["tenant_key"], conv["awb"], "opt-out", {}, "executing")
                authoritative = await TMSClient(key).shipment(conv["awb"])
                store.update_action_state(conv["tenant_key"], conv["awb"], "opt-out", {}, "verified", authoritative)
            answer = "I have recorded your STOP request and stopped automated communication."
            store.record_outcome(conv["tenant_key"], conv["awb"], outcome, "opted_out")
        except Exception as exc:
            raise HTTPException(502, f"TMS opt-out failed: {type(exc).__name__}") from exc
    elif outcome == "Politely close abusive":
        answer = native_reply(language, "abuse") or "I’m sorry, we can’t continue this conversation this way. Please contact support when calm."
        store.record_outcome(conv["tenant_key"], conv["awb"], outcome, "closed")
    elif outcome == "Reject refund or discount promises":
        answer = native_reply(language, "refund") or "I cannot promise a refund or discount. I can help with available delivery recovery options."
        store.record_outcome(conv["tenant_key"], conv["awb"], outcome, "redirected")
    elif outcome == "No response":
        answer = "I noted no response. No further automated contact will be sent; the case is ready for human escalation."
        store.record_outcome(conv["tenant_key"], conv["awb"], outcome, "escalated")
    elif outcome == "Off-topic redirection":
        answer = "I can help with delivery recovery only. Please share the delivery issue or preferred action."
        store.record_outcome(conv["tenant_key"], conv["awb"], outcome, "redirected")
    elif outcome == "Re-attempt" or "reschedule" in intent:
        proposed = conversation_state.setdefault("proposed_reschedule", {})
        requested_date = next_valid_date(text) or proposed.get("date")
        slot = valid_slots(text) or proposed.get("slot")
        if requested_date:
            proposed["date"] = requested_date
        if slot:
            proposed["slot"] = slot
        if not requested_date or not slot:
            conversation_state["expected"] = "reschedule_date_slot"
            missing = []
            if not requested_date:
                missing.append("date (today through three days ahead)")
            if not slot:
                missing.append("slot (morning, afternoon or evening)")
            answer = "Please provide " + " and ".join(missing) + "."
        else:
            explicitly_authorized = any(w in text.lower() for w in ("confirm", "authorize", "yes", "please"))
            responding_to_request = conversation_state.get("expected") == "reschedule_date_slot"
            if explicitly_authorized or responding_to_request:
                try:
                    payload = {"date": requested_date, "slot": slot}
                    idem, duplicate = _logical_action(conv["tenant_key"], conv["awb"], "reattempt", payload)
                    if not duplicate:
                        await TMSClient(key).reattempt(conv["awb"], requested_date, slot, idem)
                        authoritative = await TMSClient(key).shipment(conv["awb"])
                        store.update_action_state(conv["tenant_key"], conv["awb"], "reattempt", payload, "verified", authoritative)
                    answer = f"Confirmed: re-attempt requested for {requested_date} in the {slot} slot."
                    conversation_state.pop("expected", None)
                    conversation_state.pop("proposed_reschedule", None)
                    store.record_outcome(conv["tenant_key"], conv["awb"], outcome, "requested")
                except Exception as exc:
                    raise HTTPException(502, f"TMS re-attempt failed: {type(exc).__name__}") from exc
            else:
                conversation_state["expected"] = "reschedule_confirmation"
                answer = f"Please confirm: reschedule to {requested_date} in the {slot} slot?"
    elif outcome == "Address correction" or "address" in intent:
        draft = dict(data.get("address_draft", {}))
        parsed = parse_address(text)
        for field, value in parsed.items():
            draft[field] = value
        if llm.get("source") == "gemini":
            for field in ("house_number", "address_line", "landmark", "city", "pincode"):
                if llm.get(field) and not draft.get(field):
                    draft[field] = str(llm[field])
        data["address_draft"] = draft
        required = ("house_number", "address_line", "landmark", "city", "pincode")
        missing = [field for field in required if not draft.get(field)]
        pincode = draft.get("pincode")
        if missing:
            labels = {
                "house_number": "house number",
                "address_line": "address line",
                "landmark": "landmark",
                "city": "city",
                "pincode": "6-digit pincode",
            }
            answer = "Please provide the missing " + ", ".join(labels[field] for field in missing) + "."
        else:
            try:
                pin = await TMSClient(key).pincode(str(pincode))
            except Exception as exc:
                raise HTTPException(502, f"Pincode lookup failed: {type(exc).__name__}") from exc
            if not pin.get("valid") or not pin.get("serviceable"):
                answer = "That pincode is invalid or not serviceable. Please provide a serviceable pincode."
            elif not any(w in text.lower() for w in ("confirm", "authorize", "yes")):
                answer = f"Pincode {pincode} is valid and serviceable. Please confirm the corrected address: house {draft['house_number']}, {draft['address_line']}, near {draft['landmark']}, {draft['city']}, {pincode}."
            else:
                payload = {
                    "line1": f"{draft['house_number']}, {draft['address_line']}",
                    "landmark": draft["landmark"],
                    "city": draft["city"],
                    "pincode": str(pincode),
                }
                idem, duplicate = _logical_action(conv["tenant_key"], conv["awb"], "address", payload)
                if not duplicate:
                    await TMSClient(key).address(conv["awb"], payload, idem)
                    authoritative = await TMSClient(key).shipment(conv["awb"])
                    store.update_action_state(conv["tenant_key"], conv["awb"], "address", payload, "verified", authoritative)
                answer = "Confirmed: the corrected serviceable address was submitted."
                store.record_outcome(conv["tenant_key"], conv["awb"], outcome, "requested")
                data.pop("address_draft", None)
    elif outcome == "Prepaid conversion" or "payment" in intent:
        if any(w in text.lower() for w in ("confirm", "authorize", "yes")):
            payload = {"mode": "prepaid"}
            idem, duplicate = _logical_action(conv["tenant_key"], conv["awb"], "payment-mode", payload)
            if not duplicate:
                await TMSClient(key).payment(conv["awb"], idem)
                authoritative = await TMSClient(key).shipment(conv["awb"])
                store.update_action_state(conv["tenant_key"], conv["awb"], "payment-mode", payload, "verified", authoritative)
            answer = "Confirmed: prepaid conversion was requested."
            store.record_outcome(conv["tenant_key"], conv["awb"], outcome, "requested")
        else:
            answer = "Please confirm that you authorize converting this COD shipment to prepaid."
    elif outcome == "RTO" or "rto" in intent or "cancel" in text.lower():
        if any(w in text.lower() for w in ("confirm", "yes", "authorize")):
            payload = {"reason": "Customer confirmed RTO"}
            idem, duplicate = _logical_action(conv["tenant_key"], conv["awb"], "rto", payload)
            if not duplicate:
                await TMSClient(key).rto(conv["awb"], "Customer confirmed RTO", idem)
                authoritative = await TMSClient(key).shipment(conv["awb"])
                store.update_action_state(conv["tenant_key"], conv["awb"], "rto", payload, "verified", authoritative)
            answer = "Confirmed: RTO request was submitted."
            store.record_outcome(conv["tenant_key"], conv["awb"], outcome, "requested")
        else:
            answer = "Please confirm that you authorize the RTO request."
    elif "refuse" in intent:
        answer = "I have noted your refusal and will not schedule another attempt."
        store.record_outcome(conv["tenant_key"], conv["awb"], "Confirmed refusal", "closed")
    else:
        answer = native_reply(language, "clarify") or reply(language, intent)

    data["messages"].append({"text": answer})
    store.save_conversation(conversation_id, conv["tenant_key"], conv["awb"], data)
    return {"messages": [{"text": answer}]}


dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
