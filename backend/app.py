import asyncio
import hashlib
import json
import os
import re
import secrets
import statistics
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Depends
from fastapi.staticfiles import StaticFiles
from .agent import (detect_language, intents, next_valid_date, valid_slots, classify_outcome,
                    native_reply, extract_explicit_address, is_confirmation)
from .gemini import GeminiProvider
from . import voice
from .state import StateStore, PostgresStateStore
from .tms import TMSClient
from .advanced import compile_plan, missing_fields, shipment_matches, plan_summary, OUTCOMES
from .intelligence import DEFAULT_POLICY, ACTIONS, priority, recommendation, root_causes

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
ENABLE_EVAL = os.getenv("ENABLE_EVAL_API", "true").lower() == "true"
DATABASE_URL = os.getenv("DATABASE_URL", "")
if DATABASE_URL.startswith(("postgres://", "postgresql://")):
    try:
        store = PostgresStateStore(DATABASE_URL)
    except Exception:
        if os.getenv("RENDER"):
            raise RuntimeError("Production PostgreSQL connection unavailable")
        store = StateStore("rescue_iq.db")
else:
    store = StateStore(DATABASE_URL.replace("sqlite:///", "") if DATABASE_URL else "rescue_iq.db")
app = FastAPI(title="RESCUE IQ", version="1.0")
conversation_keys = {}
gemini = GeminiProvider()
ndr_cache = {"rows": [], "total": 0, "synced_at": None, "running": False, "error": None}
action_locks = defaultdict(asyncio.Lock)
sync_task = None


def now():
    return datetime.now(timezone.utc).isoformat()


def tenant_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _default_tenant():
    return tenant_hash(os.getenv("TMS_API_KEY", ""))


def default_client():
    key = os.getenv("TMS_API_KEY")
    if not key:
        raise HTTPException(503, "TMS_API_KEY is not configured")
    return TMSClient(key)


def require_operator(x_operator_key: str | None = Header(default=None)):
    required = os.getenv("OPERATOR_API_KEY") or os.getenv("OPERATOR_PASSWORD")
    if not required:
        if os.getenv("RENDER"):
            raise HTTPException(503, "Operator credentials not configured")
        return True
    if not x_operator_key or not secrets.compare_digest(x_operator_key, required):
        raise HTTPException(401, "Operator authentication required")
    return True


def _mask_public(text: str) -> str:
    text = re.sub(r"\b\d{10,12}\b", "[PHONE]", str(text))
    text = re.sub(r"\b\d{6}\b", "[PIN]", text)
    return re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[EMAIL]", text)


def msg(text, role="agent"):
    return {"text": text, "role": role, "at": now()}


def row_public(r):
    row={k:r.get(k) for k in ("ndr_id","awb","brand","reason_code","attempt_no","attempted_at","payment_mode","status","cod_amount") if k in r}
    addr=r.get("address") or {}
    if not isinstance(addr,dict): addr={}
    row["region"]=addr.get("city") or addr.get("state") or r.get("destination_city") or r.get("city") or "Unspecified"
    row["priority"]=priority(row)
    return row


def take_status(awb):
    return store.is_takeover(_default_tenant(), awb)


def brand_policy(brand):
    value=store.get_setting(_default_tenant(),"brand:"+str(brand or "").lower())
    return {**DEFAULT_POLICY,"reminder_minutes":max(5,int(os.getenv("REMINDER_INTERVAL_MINUTES","30"))),**(value or {})}


@app.get("/api/operations/intelligence")
async def intelligence(_operator=Depends(require_operator)):
    rows=ndr_cache["rows"]
    ordered=sorted(rows,key=lambda r:priority(r)["score"],reverse=True)
    verified=store.list_settings(_default_tenant(),"rescue:")
    costs=[v["actual_cost"] for v in verified.values() if v.get("actual_cost") is not None]
    return {"cached":len(rows),"total":ndr_cache["total"],"complete":bool(ndr_cache["synced_at"]),
            "priority_queue":[{**r,"plan":recommendation(r,brand_policy(r.get("brand")))} for r in ordered[:20]],
            **root_causes(rows),"verified_rescues":len(verified),"costed_rescues":len(costs),
            "actual_cost_per_rescue":round(sum(costs)/len(costs),2) if costs else None}


@app.get("/api/operations/policy")
async def get_policy(brand:str,_operator=Depends(require_operator)):
    return {"brand":brand,"policy":brand_policy(brand)}


@app.post("/api/operations/policy")
async def save_policy(payload:dict,_operator=Depends(require_operator)):
    brand=str(payload.get("brand") or "").strip()
    if not brand or len(brand)>120: raise HTTPException(422,"Brand required")
    p={**DEFAULT_POLICY,**(payload.get("policy") or {})}
    if p["tone"] not in ("friendly","formal","concise") or p["language"] not in ("auto","en","hi","hinglish","ta"): raise HTTPException(422,"Invalid tone or language")
    if not isinstance(p["allowed_actions"],list) or any(x not in ACTIONS for x in p["allowed_actions"]): raise HTTPException(422,"Invalid action policy")
    try:
        p["reminder_minutes"]=int(p["reminder_minutes"])
        for field in ("rto_cost","message_cost","human_cost"): p[field]=float(p[field])
        if not 5<=p["reminder_minutes"]<=1440 or any(not 0<=p[field]<=100000 for field in ("rto_cost","message_cost","human_cost")): raise ValueError()
    except (ValueError,TypeError): raise HTTPException(422,"Invalid cost or reminder interval")
    p={k:p[k] for k in DEFAULT_POLICY}
    store.set_setting(_default_tenant(),"brand:"+brand.lower(),p)
    return {"brand":brand,"policy":p}


@app.get("/api/operations/plan/{awb}")
async def plan(awb:str,_operator=Depends(require_operator)):
    r=next((r for r in ndr_cache["rows"] if r.get("awb")==awb),None)
    if r is None:
        try: r=row_public(await default_client().ndr(awb))
        except Exception as exc: raise HTTPException(502,"Could not load shipment exception") from exc
    return {**recommendation(r,brand_policy(r.get("brand"))),"ledger":store.list_actions(_default_tenant(),awb)}


@app.post("/api/operations/verify-rescue")
async def verify_rescue(payload:dict,_operator=Depends(require_operator)):
    awb=str(payload.get("awb") or "").strip()
    if not awb: raise HTTPException(422,"AWB required")
    if not any(x["action"] in ("reattempt","address","payment-mode") and x["state"] in ("acknowledged","verified") for x in store.list_actions(_default_tenant(),awb)):
        raise HTTPException(409,"No recorded recovery action for this shipment")
    try: shipment=await default_client().shipment(awb)
    except Exception as exc: raise HTTPException(502,"Unable to verify TMS status") from exc
    if str(shipment.get("status","")).lower() not in ("delivered","delivery_success","delivery_completed"): raise HTTPException(409,"TMS has not confirmed delivery; not counted as rescued")
    cost=payload.get("actual_cost")
    try:
        if cost is not None:
            cost=float(cost)
            if not 0<=cost<=100000: raise ValueError()
    except (TypeError,ValueError): raise HTTPException(422,"Invalid actual recovery cost")
    old=store.get_setting(_default_tenant(),"rescue:"+awb) or {}
    if cost is None: cost=old.get("actual_cost")
    record={"awb":awb,"actual_cost":cost,"verified_at":now()}
    store.set_setting(_default_tenant(),"rescue:"+awb,record)
    return record


@app.get("/api/health")
async def health():
    return {"status":"ok","service":"RESCUE IQ"}


@app.get("/api/operations/session")
async def session(_operator=Depends(require_operator)):
    return {"authenticated":True,"database":"PostgreSQL" if isinstance(store,PostgresStateStore) else "SQLite","gemini_configured":bool(gemini.api_key)}


@app.get("/api/ndr")
async def live_ndr(page:int=1, per_page:int=50, _operator=Depends(require_operator)):
    try:
        body = await default_client().ndr_page(max(1,page), max(1,min(100,per_page)))
        ndr_cache["total"]=body.get("total",ndr_cache["total"])
        return {**body,"data":[row_public(r) for r in body.get("data",[])]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"TMS lookup failed: {type(e).__name__}")


async def sync_worker(client):
    try:
        page=1
        gathered={}
        while page:
            body=await client.ndr_page(page,50)
            for row in body.get("data",[]):
                gathered[row.get("ndr_id") or row.get("awb")]=row_public(row)
            ndr_cache.update(rows=list(gathered.values()),total=body.get("total",len(gathered)))
            page=body.get("next_page")
        ndr_cache.update(synced_at=now(),error=None)
    except Exception as e:
        ndr_cache["error"]="TMS sync failed: "+type(e).__name__
    finally:
        ndr_cache["running"]=False


@app.post("/api/ndr/sync")
async def sync_ndr(_operator=Depends(require_operator)):
    global sync_task
    if not ndr_cache["running"]:
        client=default_client()
        ndr_cache.update(running=True,error=None,synced_at=None,rows=[])
        sync_task=asyncio.create_task(sync_worker(client))
    return {"running":True,"fetched":len(ndr_cache["rows"]),"total":ndr_cache["total"]}


@app.get("/api/ndr/view")
async def ndr_view(page:int=1, per_page:int=50, search:str="",brand:str="",reason:str="",status:str="",_operator=Depends(require_operator)):
    page=max(1,page)
    per_page=max(1,min(100,per_page))
    filtered_query=bool(search or brand or reason or (status and status!="open"))
    # Direct server pagination keeps all pages usable immediately; full sync supports cross-page filters.
    if not filtered_query and not ndr_cache["synced_at"]:
        body=await live_ndr(page,per_page,True)
        return {"data":body["data"],"page":page,"per_page":per_page,"total":body.get("total",len(body["data"])),
                "open_total":body.get("total",0),"running":ndr_cache["running"],"fetched":len(ndr_cache["rows"]),"complete":False,"error":ndr_cache["error"]}
    if filtered_query and not ndr_cache["synced_at"] and not ndr_cache["running"]:
        await sync_ndr(True)
    def matches(r):
        hay=" ".join(str(r.get(k,"")) for k in ("awb","brand","reason_code","payment_mode")).lower()
        return ((not search or search.lower() in hay) and (not brand or brand.lower() in str(r.get("brand","")).lower())
                and (not reason or reason.lower()==str(r.get("reason_code","")).lower())
                and (not status or status.lower()==str(r.get("status") or "open").lower()))
    rows=[r for r in ndr_cache["rows"] if matches(r)]
    start=(page-1)*per_page
    return {"data":rows[start:start+per_page],"page":page,"per_page":per_page,"total":len(rows),
            "open_total":ndr_cache["total"],"synced_at":ndr_cache["synced_at"],"running":ndr_cache["running"],
            "fetched":len(ndr_cache["rows"]),"complete":bool(ndr_cache["synced_at"]),"error":ndr_cache["error"]}


@app.get("/api/ndr/sync-status")
async def sync_status(_operator=Depends(require_operator)):
    return {k:v for k,v in ndr_cache.items() if k!="rows"} | {"fetched":len(ndr_cache["rows"])}


@app.post("/api/operations/synthetic")
async def synthetic(payload:dict,_operator=Depends(require_operator)):
    reason=payload.get("reason_code","CUSTOMER_NOT_REACHABLE")
    language=payload.get("language","en")
    if not re.fullmatch(r"[A-Z_]{3,60}",str(reason)) or language not in ("en","hi","hinglish","ta"):
        raise HTTPException(422,"Invalid sample settings")
    try:
        result=await default_client().create_ndr(reason,language)
        # expose only shipment identifiers
        ndr_cache["synced_at"]=None
        return {"awb":result.get("awb") or (result.get("ndr") or {}).get("awb") or (result.get("shipment") or {}).get("awb")}
    except Exception as e:
        raise HTTPException(502,"Sandbox create failed: "+type(e).__name__)


@app.get("/api/operations/metrics")
async def operations_metrics(_operator=Depends(require_operator)):
    base=store.metrics(_default_tenant())
    conversations=store.list_conversations(_default_tenant())
    contacted=set(); resolved=set(); scheduled=set(); opted=set(); paused=set(); durations=[]
    for item in conversations:
        d=item["data"]; awb=item["awb"]
        if d.get("responded") or any(m.get("role")=="customer" for m in d.get("messages",[])): contacted.add(awb)
        if d.get("closed"): resolved.add(awb)
        if d.get("resolved_at") and d.get("action") in ("reattempt","address","payment-mode","rto","opt-out"):
            resolved.add(awb)
        if d.get("action")=="reattempt": scheduled.add(awb)
        if d.get("opted_out"): opted.add(awb)
        if take_status(awb): paused.add(awb)
        if d.get("created_at") and d.get("resolved_at"):
            try: durations.append((datetime.fromisoformat(d["resolved_at"])-datetime.fromisoformat(d["created_at"])).total_seconds()/60)
            except ValueError: pass
    verified=store.list_settings(_default_tenant(),"rescue:")
    return {**base,"contacted":len(contacted),"resolved":len(resolved),"scheduled":len(scheduled),
            "opted_out":len(opted),"human_takeover":len(paused),"avg_resolution_min":round(sum(durations)/len(durations),1) if durations else None,"median_resolution_min":round(statistics.median(durations),1) if durations else None,
            "confirmed_rescues":len(verified) if verified else None,"rescued_percentage":round(100*len(verified)/len(contacted),1) if verified and contacted else None,"recovery_rate":round(100*len(resolved)/len(contacted),1) if contacted else None,
            "reasons":dict(Counter(r.get("reason_code") or "Unknown" for r in ndr_cache["rows"])),
            "brands":dict(Counter(r.get("brand") or "Unknown" for r in ndr_cache["rows"])),
            "languages":dict(Counter(x["data"].get("language","unknown") for x in conversations)),
            "cached_rows":len(ndr_cache["rows"]),"open_total":ndr_cache["total"],"sync_complete":bool(ndr_cache["synced_at"]),
            "ai":gemini.stats,"database":"PostgreSQL" if isinstance(store,PostgresStateStore) else "SQLite"}


def get_operator_conversation(cid):
    c=store.get_conversation_by_id(cid)
    if not c or c["tenant_key"]!=_default_tenant():
        raise HTTPException(404,"Conversation not found")
    return c


@app.get("/api/operations/conversations")
async def operations_conversations(_operator=Depends(require_operator)):
    return {"data":[{"id":item["id"],"awb":item["awb"],"human":take_status(item["awb"]),
                     "closed":bool(item["data"].get("closed")),"language":item["data"].get("language","en"),
                     "messages":[{**m,"text":_mask_public(m.get("text",""))} for m in item["data"].get("messages",[])]}
                    for item in store.list_conversations(_default_tenant())]}


@app.post("/api/operations/takeover")
async def operations_takeover(payload:dict,_operator=Depends(require_operator)):
    awb=payload.get("awb")
    active=payload.get("active")
    if not awb or not isinstance(active,bool): raise HTTPException(422,"awb and boolean active are required")
    async with action_locks[(_default_tenant(),awb)]:
        store.set_takeover(_default_tenant(),awb,active,str(payload.get("note",""))[:250])
        for item in store.list_conversations(_default_tenant()):
            if item["awb"]==awb:
                d=item["data"]
                d["takeover"]=active
                d["messages"].append(msg("Human operator has taken control." if active else "AI automation has resumed.","system"))
                store.save_conversation(item["id"],_default_tenant(),awb,d)
    return {"awb":awb,"active":active}


@app.get("/api/shipments/{awb}")
async def live_shipment(awb:str,_operator=Depends(require_operator)):
    try:
        data=await default_client().shipment(awb)
        safe={k:v for k,v in data.items() if k not in ("customer","address","items")}
        addr=data.get("address") or {}
        safe["address"]={"city":addr.get("city"),"pincode": "[MASKED]" if addr.get("pincode") else None}
        safe["timeline"]=[{"at":e.get("at"),"event":e.get("event"),"detail":_mask_public(e.get("detail",""))} for e in data.get("timeline",[])]
        safe["human"]=take_status(awb)
        safe["conversations"]=[{"id":x["id"],"language":x["data"].get("language"),"closed":x["data"].get("closed",False)} for x in store.list_conversations(_default_tenant()) if x["awb"]==awb]
        return safe
    except HTTPException: raise
    except Exception as e: raise HTTPException(502,"TMS lookup failed: "+type(e).__name__)


OPENERS={
 "en":{"default":"Hello! Your delivery attempt was unsuccessful. How can we help you receive your order?","ADDRESS":"Hello! We couldn't locate your address. Please share the corrected address, landmark and pincode.","COD":"Hello! Your cash-on-delivery payment was not ready. Would you like a new delivery slot or prepaid conversion?","REFUSED":"Hello! The courier reported that the order was refused. Would you like to keep the order or return it?"},
 "hi":{"default":"नमस्ते! आपकी डिलीवरी नहीं हो पाई। कृपया बताएं कि हम कैसे मदद करें।","ADDRESS":"नमस्ते! कृपया सही पता, लैंडमार्क और पिनकोड बताएं।","COD":"नमस्ते! क्या आप नई डिलीवरी तारीख या प्रीपेड भुगतान चाहते हैं?","REFUSED":"क्या आप ऑर्डर प्राप्त करना चाहते हैं या वापस करना चाहते हैं?"},
 "ta":{"default":"வணக்கம்! உங்கள் டெலிவரி நடைபெறவில்லை. எவ்வாறு உதவலாம்?","ADDRESS":"சரியான முகவரி, அடையாளம் மற்றும் PIN குறியீட்டை அனுப்புங்கள்.","COD":"புதிய டெலிவரி நேரமா அல்லது முன்பணம் செலுத்த விரும்புகிறீர்களா?","REFUSED":"ஆர்டரை பெற விரும்புகிறீர்களா அல்லது திருப்பி அனுப்பவா?"},
 "hinglish":{"default":"Namaste! Delivery nahi ho payi. Aapko kab aur kaise delivery chahiye?","ADDRESS":"Namaste! Sahi address, landmark aur pincode bataiye.","COD":"Cash ready nahi tha. Naya delivery slot ya prepaid payment chahiye?","REFUSED":"Order lena hai ya return karna hai?"}
}


async def create_conversation(awb,key,operator=False):
    if not awb or not key: raise HTTPException(422,"awb and tms_api_key are required")
    client=TMSClient(key)
    try:
        shipment=await client.shipment(awb)
        ndr=await client.ndr(awb)
    except Exception as e: raise HTTPException(502,"TMS lookup failed: "+type(e).__name__)
    tenant=tenant_hash(key)
    if operator:
        existing=next((x for x in reversed(store.list_conversations(tenant)) if x["awb"]==awb and not x["data"].get("closed")),None)
        if existing:
            return {"conversation_id":existing["id"],"messages":existing["data"].get("messages",[])}
    cid=str(uuid.uuid4())
    language=(ndr.get("customer") or {}).get("language") or ndr.get("language") or "en"
    if language not in OPENERS: language="en"
    reason=str(ndr.get("reason_code","")).upper()
    category=next((x for x in ("ADDRESS","COD","REFUSED") if x in reason),"default")
    policy=brand_policy(ndr.get("brand") or shipment.get("brand")) if operator else DEFAULT_POLICY
    if policy["language"]!="auto": language=policy["language"]
    opener=OPENERS[language][category]
    if policy["tone"]=="formal" and language=="en": opener="Dear customer, "+opener.removeprefix("Hello! ")
    if policy["tone"]=="concise" and language=="en": opener=opener.removeprefix("Hello! ")
    conversation_keys[cid]=key
    closed=bool(shipment.get("opted_out") or store.get_setting(tenant,"optout:"+awb))
    if closed: opener="This shipment has opted out. Automated contact is disabled."
    data={"messages":[msg(opener)],"shipment":shipment,"ndr":ndr,"language":language,
          "created_at":now(),"closed":closed,"opted_out":closed,"operator_only":operator,"conversation_state":{},"brand_policy":policy}
    store.save_conversation(cid,tenant,awb,data,key)
    if not closed:
        store.schedule_reminder(str(uuid.uuid4()),tenant,awb,cid,
            (datetime.utcnow()+timedelta(minutes=int(policy["reminder_minutes"]))).isoformat())
    return {"conversation_id":cid,"messages":data["messages"] if operator else [{"text":opener}]}


@app.post("/api/eval/conversations")
async def eval_create(payload:dict):
    if not ENABLE_EVAL: raise HTTPException(404,"Evaluation API disabled")
    return await create_conversation(payload.get("awb"),payload.get("tms_api_key"))


@app.post("/api/operations/conversations")
async def operations_create_conversation(payload:dict,_operator=Depends(require_operator)):
    return await create_conversation(payload.get("awb"),os.getenv("TMS_API_KEY"),True)


@app.get("/api/operations/conversations/{cid}")
async def conversation_get(cid:str,_operator=Depends(require_operator)):
    conv=get_operator_conversation(cid)
    d=json.loads(conv["data"])
    return {"conversation_id":cid,"awb":conv["awb"],"messages":d.get("messages",[]),"human":take_status(conv["awb"]),
            "closed":d.get("closed",False),"language":d.get("language","en"),"decision_log":d.get("decision_log",[]),"multi_plan":[{"action":x["action"],"state":x["state"],"depends_on":x["depends_on"]} for x in (d.get("multi_plan") or d.get("last_multi_plan") or [])]}


@app.post("/api/operations/conversations/{cid}/language")
async def set_conversation_language(cid:str,payload:dict,_operator=Depends(require_operator)):
    language=payload.get("language")
    if language not in ("auto","en","hi","hinglish","ta"):raise HTTPException(422,"Invalid language")
    conv=get_operator_conversation(cid)
    async with action_locks[(conv["tenant_key"],conv["awb"])]:
        conv=get_operator_conversation(cid);d=json.loads(conv["data"])
        if language=="auto":d.pop("preferred_language",None)
        else:d["preferred_language"]=language;d["language"]=language
        store.save_conversation(cid,conv["tenant_key"],conv["awb"],d)
    return {"language":language}


@app.post("/api/operations/conversations/{cid}/operator-message")
async def operator_message(cid:str,payload:dict,_operator=Depends(require_operator)):
    conv=get_operator_conversation(cid)
    async with action_locks[(conv["tenant_key"],conv["awb"])]:
        conv=get_operator_conversation(cid);d=json.loads(conv["data"])
        if d.get("opted_out") or d.get("closed") or store.get_setting(conv["tenant_key"],"optout:"+conv["awb"]): raise HTTPException(409,"Conversation closed")
        if not take_status(conv["awb"]): raise HTTPException(409,"Take human control first")
        text=str(payload.get("text","")).strip()
        if not text: raise HTTPException(422,"Message required")
        d["messages"].append(msg(text[:2000],"operator"))
        store.save_conversation(cid,conv["tenant_key"],conv["awb"],d)
        return {"messages":[d["messages"][-1]]}


def local(language,en,hi=None,ta=None,hinglish=None):
    return {"en":en,"hi":hi or en,"ta":ta or en,"hinglish":hinglish or en}.get(language,en)


def _logical_action(tenant,awb,action,payload):
    previous=store.find_action(tenant,awb,action,payload)
    if previous: return previous["idempotency_key"],previous["state"] in ("verified","acknowledged")
    fingerprint=json.dumps([tenant,awb,action,payload],sort_keys=True)
    idem=str(uuid.uuid5(uuid.NAMESPACE_URL,fingerprint))
    store.ledger_action(idem,tenant,awb,action,idem,"pending",payload)
    return idem,False


async def execute_action(conv,key,data,action,payload,outcome):
    tenant,awb=conv["tenant_key"],conv["awb"]
    policy=data.get("brand_policy") or DEFAULT_POLICY
    if action!="opt-out" and action not in policy["allowed_actions"]:
        data["policy_blocked"]=action
        return False
    previous=store.find_action(tenant,awb,action,payload)
    idem,duplicate=_logical_action(tenant,awb,action,payload)
    client=TMSClient(key)
    if previous and previous["state"]!="verified":
        try:
            authoritative=await client.shipment(awb)
            if shipment_matches(action,payload,authoritative):
                store.update_action_state(tenant,awb,action,payload,"verified",authoritative)
                duplicate=True
                store.record_outcome(tenant,awb,outcome,"opted_out" if action=="opt-out" else "requested")
        except Exception: pass
    if not duplicate:
        try:
            if action=="reattempt": result=await client.reattempt(awb,payload["date"],payload["slot"],idem)
            elif action=="address": result=await client.address(awb,payload,idem)
            elif action=="payment-mode": result=await client.payment(awb,idem)
            elif action=="rto": result=await client.rto(awb,payload["reason"],idem)
            else: result=await client.opt_out(awb,idem)
            store.update_action_state(tenant,awb,action,payload,"acknowledged",result)
        except Exception as e:
            store.update_action_state(tenant,awb,action,payload,"unknown",{"error":type(e).__name__})
            return False
        try:
            authoritative=await client.shipment(awb)
            data["shipment"]=authoritative
            matched = shipment_matches(action,payload,authoritative)
            if matched: store.update_action_state(tenant,awb,action,payload,"verified",authoritative)
        except Exception: pass
        store.record_outcome(tenant,awb,outcome,"opted_out" if action=="opt-out" else "requested")
    data["action"]=action;data["resolved_at"]=now()
    if action in ("rto","opt-out"): data["closed"]=True
    if action=="opt-out": data["opted_out"]=True
    if action in ("reattempt","rto","opt-out"): ndr_cache["synced_at"]=None
    return True


async def process_message(cid,text,operator=False):
    conv=store.get_conversation_by_id(cid)
    if not conv: raise HTTPException(404,"Conversation not found")
    if operator and conv["tenant_key"]!=_default_tenant(): raise HTTPException(404,"Conversation not found")
    async with action_locks[(conv["tenant_key"],conv["awb"])]:
        conv=store.get_conversation_by_id(cid)
        d=json.loads(conv["data"])
        if d.get("operator_only") and not operator: raise HTTPException(404,"Conversation not found")
        key=conversation_keys.get(cid)
        if not key and conv.get("credential"):
            try: key=store.decrypt(conv["credential"])
            except Exception: pass
        if not key: raise HTTPException(409,"Conversation credentials unavailable; start a new conversation")
        text=str(text).strip()[:3000]
        language=detect_language(text)
        language=d.get("preferred_language") or language
        if is_confirmation(text) or re.fullmatch(r"[\d\s-]+",text): language=d.get("language",language)
        d["language"]=language
        d["messages"].append(msg(text,"customer"));d["responded"]=True
        state=d.setdefault("conversation_state",{})
        outcome=classify_outcome(text)
        explicit_stop=outcome=="STOP opt-out" or bool(re.search(r"\bstop\s+(?:all\s+)?(?:messages|calls|contact|communication)|\b(unsubscribe|opt[\s-]?out)\b",text,re.I))
        confirmed=is_confirmation(text)
        pending=state.get("expected")
        # STOP is honored even during human takeover. Other closed cases cannot execute actions.
        if explicit_stop and not d.get("opted_out"):
            if await execute_action(conv,key,d,"opt-out",{},"STOP opt-out"):
                answer=local(language,"You are opted out. Automated contact has stopped.","आपकी अनुरोध दर्ज हो गया है। अब संदेश नहीं भेजेंगे।","உங்கள் கோரிக்கை பதிவு செய்யப்பட்டது. இனி தானியங்கு செய்திகள் இல்லை.","Opt-out ho gaya. Ab automated contact band hai.")
            else: answer="Automatic contact paused. TMS opt-out could not be verified; an operator should check."
            d["closed"]=True;d["opted_out"]=True;d.pop("multi_plan",None);store.set_setting(conv["tenant_key"],"optout:"+conv["awb"],{"at":now()});state.clear()
        elif d.get("opted_out") or d.get("closed") or store.get_setting(conv["tenant_key"],"optout:"+conv["awb"]):
            answer="This conversation is closed. No further automated actions will be taken."
        elif store.is_takeover(conv["tenant_key"],conv["awb"]):
            answer="A human operator is handling your case. AI automation is paused."
        else:
            # Gemini is advisory: no customer address or tool instruction is sent; local policy owns writes.
            llm=await gemini.understand(text)
            d["ai_source"]=llm.get("source","fallback")
            if outcome=="Off-topic redirection" and not pending:
                advisory=llm.get("intents",[])
                if "reschedule" in advisory and (next_valid_date(text) or valid_slots(text)): outcome="Re-attempt"
            if outcome not in ("STOP opt-out","Politely close abusive","Reject refund or discount promises") and pending:
                if re.match(r"^(?:no\b|nahi\b|नहीं|இல்லை)",text,re.I) and len(text.split())<=3:
                    state.clear();d.pop("address_draft",None);answer="Okay, I will not make that change. Please tell me what you prefer."
                    d["messages"].append(msg(answer));store.save_conversation(cid,conv["tenant_key"],conv["awb"],d)
                    return {"messages":[{"text":answer}]}
                if pending=="reschedule" and (confirmed or next_valid_date(text) or valid_slots(text) or outcome=="Re-attempt"): outcome="Re-attempt"
                elif pending=="address" and (confirmed or extract_explicit_address(text)): outcome="Address correction"
                elif confirmed and pending=="prepaid": outcome="Prepaid conversion"
                elif confirmed and pending=="rto": outcome="RTO"
            multi=compile_plan(text,(d.get("shipment",{}).get("address") or {}).get("city",""))
            active=d.get("multi_plan") or []
            multi_handled=False
            if outcome in ("Politely close abusive","Reject refund or discount promises","RTO"):
                if not (confirmed and active): d.pop("multi_plan",None)
            elif multi:
                d["multi_plan"]=multi
                state.clear()
                missing=missing_fields(multi)
                if missing:
                    d.pop("multi_plan",None)
                    answer="Please restate both requests including these missing details: "+", ".join(missing)+". No action has been taken."
                elif any(step["action"] not in d.get("brand_policy",DEFAULT_POLICY)["allowed_actions"] for step in multi):
                    d.pop("multi_plan",None);answer="The combined request requires human review under brand policy. No changes made."
                else:
                    answer=local(language,"Please confirm both changes: "+plan_summary(multi)+". Reply YES to execute in dependency order.", "दोनों बदलावों की पुष्टि करें: "+plan_summary(multi)+". YES लिखें।","இரண்டு மாற்றங்களையும் உறுதிப்படுத்தவும்: "+plan_summary(multi)+". YES என பதிலளிக்கவும்.")
                multi_handled=True
            elif active and confirmed:
                multi_handled=True
                remaining=[step for step in active if step["state"]!="completed"]
                missing=missing_fields(remaining)
                if missing:
                    answer="The pending plan needs updated details: "+", ".join(missing)+". No additional change made."
                else:
                    answer="All confirmed changes were acknowledged by TMS."
                    for step in active:
                        if step["state"]=="completed":continue
                        action,payload=step["action"],step["payload"]
                        if action=="address":
                            try: verified=await TMSClient(key).pincode(str(payload["pincode"]))
                            except Exception: verified={}
                            if not (verified.get("valid") and verified.get("serviceable")):
                                step["state"]="blocked";answer="Pincode not verified. Remaining actions paused; no dependent change made.";break
                        step["state"]="executing"
                        store.save_conversation(cid,conv["tenant_key"],conv["awb"],d)
                        if await execute_action(conv,key,d,action,payload,OUTCOMES[action]):
                            receipt=store.find_action(conv["tenant_key"],conv["awb"],action,payload)
                            if not receipt or receipt["state"]!="verified":
                                step["state"]="awaiting_verification";answer="TMS acknowledged "+action+" but read-back is not verified. Reply YES to recheck before dependent changes.";break
                            step["state"]="completed"
                            store.save_conversation(cid,conv["tenant_key"],conv["awb"],d)
                        else:
                            step["state"]="failed";answer="Partial plan paused at "+action+". Reply YES to retry only the unfinished steps, or NO to cancel remaining changes.";break
                    if all(step["state"]=="completed" for step in active):
                        d["last_multi_plan"]=active;d.pop("multi_plan",None)
                        state.clear()
            elif active:
                d.pop("multi_plan",None)
                if re.match(r"^(?:no\b|nahi\b|नहीं|இல்லை)",text,re.I):
                    multi_handled=True;answer="Remaining changes cancelled. Already completed actions are not reversed."
            if multi_handled: pass
            elif outcome=="Politely close abusive":
                answer=native_reply(language,"abuse") or "We cannot continue this conversation this way. Please contact support."
                d["closed"]=True;d["resolved_at"]=now();state.clear()
                store.record_outcome(conv["tenant_key"],conv["awb"],outcome,"closed")
            elif outcome=="Reject refund or discount promises":
                answer=native_reply(language,"refund") or "I cannot promise a refund or discount. I can help with delivery recovery."
            elif outcome=="Re-attempt":
                if pending!="reschedule": state.clear()
                state["expected"]="reschedule"
                proposed=state.setdefault("proposed_reschedule",{})
                date=next_valid_date(text)
                slot=valid_slots(text)
                if date: proposed["date"]=date
                elif re.search(r"\d{4}-\d{2}-\d{2}|tomorrow|today|monday|tuesday|wednesday|thursday|friday|saturday|sunday|\bkal\b|कल|நாளை",text,re.I): proposed.pop("date",None)
                if slot: proposed["slot"]=slot
                if proposed.get("date") and proposed.get("slot") and next_valid_date(proposed["date"]):
                    # Explicit request and direct answer to clarification authorize a slot.
                    explicit=confirmed or pending=="reschedule" or bool(re.search(r"\b(please|deliver|come|reschedule|works|aa jao)\b|भेज|ஆக",text,re.I))
                    if explicit:
                        payload={"date":proposed["date"],"slot":proposed["slot"]}
                        if await execute_action(conv,key,d,"reattempt",payload,outcome):
                            answer=local(language,f"Confirmed: re-attempt requested for {payload['date']} in the {payload['slot']} slot.",
                                         f"पुष्टि: {payload['date']} को {payload['slot']} में दोबारा डिलीवरी होगी।",
                                         f"உறுதி: {payload['date']} அன்று {payload['slot']} நேரத்தில் மீண்டும் டெலிவரி கோரப்பட்டது.",
                                         f"Confirm ho gaya: {payload['date']}, {payload['slot']} delivery request.")
                            state.clear()
                        else: answer="TMS did not confirm the schedule. Please retry the same request."
                    else: answer=local(language,f"Please confirm {proposed['date']}, {proposed['slot']}?",f"क्या {proposed['date']}, {proposed['slot']} सही है?",f"{proposed['date']}, {proposed['slot']} சரியா?")
                else:
                    answer=local(language,"Please provide a valid date (today through three days ahead, not Sunday) and a morning, afternoon or evening slot.",
                                 "कृपया सही तारीख (आज से तीन दिन तक, रविवार नहीं) और सुबह, दोपहर या शाम बताएं।",
                                 "சரியான தேதியையும் (இன்று முதல் மூன்று நாட்கள், ஞாயிறு தவிர) காலை, மதியம் அல்லது மாலை நேரத்தையும் கூறுங்கள்.",
                                 "Sahi date (aaj se teen din, Sunday nahi) aur subah, dopahar ya shaam bataiye.")
            elif outcome=="Address correction" or (pending=="address" and confirmed):
                state["expected"]="address"
                draft=d.setdefault("address_draft",{})
                parsed=extract_explicit_address(text)
                draft.update(parsed)
                if not draft.get("city"): draft["city"]=(d.get("shipment",{}).get("address") or {}).get("city","")
                line=draft.get("address_line");pin=draft.get("pincode")
                missing=[k for k,val in (("address",line),("landmark",draft.get("landmark")),("city",draft.get("city")),("6-digit pincode",pin)) if not val]
                if missing: answer=local(language,"Please provide the missing "+", ".join(missing)+".",native_reply("hi","address"),native_reply("ta","address"))
                else:
                    try: service=await TMSClient(key).pincode(str(pin))
                    except Exception: service={}
                    if not service.get("valid") or not service.get("serviceable"):
                        draft.pop("pincode",None);answer=local(language,"Pincode not verified as serviceable. Please provide a valid 6-digit pincode.","कृपया सही, सेवा योग्य पिनकोड भेजें।","சரியான சேவை செய்யக்கூடிய PIN குறியீட்டை அனுப்புங்கள்.")
                    elif not confirmed or parsed:
                        answer=local(language,f"Please confirm address: {line}, near {draft['landmark']}, {draft['city']}, {pin}.",
                                     f"कृपया पता पुष्टि करें: {line}, {draft['landmark']}, {draft['city']}, {pin}।",
                                     f"முகவரியை உறுதிப்படுத்துங்கள்: {line}, {draft['landmark']}, {draft['city']}, {pin}.")
                    else:
                        payload={"line1":line,"landmark":draft["landmark"],"city":draft["city"],"pincode":str(pin)}
                        if await execute_action(conv,key,d,"address",payload,outcome):
                            answer=local(language,"Confirmed: corrected address submitted.","पता अपडेट कर दिया गया है।","சரியான முகவரி புதுப்பிக்கப்பட்டது.");state.clear();d.pop("address_draft",None)
                        else: answer="TMS could not confirm the address update. Please retry."
            elif outcome in ("Prepaid conversion","RTO"):
                kind="prepaid" if outcome=="Prepaid conversion" else "rto"
                if confirmed and pending==kind:
                    action="payment-mode" if kind=="prepaid" else "rto"
                    payload={"mode":"prepaid"} if kind=="prepaid" else {"reason":"Customer confirmed RTO"}
                    if await execute_action(conv,key,d,action,payload,outcome):
                        answer=local(language,"Confirmed: "+("prepaid conversion requested." if kind=="prepaid" else "return to origin requested."),
                                     "प्रीपेड भुगतान का अनुरोध दर्ज है।" if kind=="prepaid" else "वापसी का अनुरोध दर्ज है।",
                                     "முன்பணம் மாற்ற கோரப்பட்டது." if kind=="prepaid" else "திருப்பி அனுப்ப கோரப்பட்டது.")
                        state.clear()
                    else: answer="TMS could not confirm the change. Please retry."
                else:
                    state.clear();state["expected"]=kind
                    answer=local(language,"Please confirm that you want to "+("switch to prepaid payment." if kind=="prepaid" else "return the order."),
                                 "प्रीपेड करने की पुष्टि करें।" if kind=="prepaid" else "ऑर्डर वापस करने की पुष्टि करें।",
                                 "முன்பணம் மாற்றுவதை உறுதிப்படுத்துங்கள்." if kind=="prepaid" else "ஆர்டரை திருப்பி அனுப்ப உறுதிப்படுத்துங்கள்.")
            else: answer=native_reply(language,"clarify") or "I can help with your delivery: share a preferred date and slot, corrected address, payment change or refusal."
        if d.pop("policy_blocked",None):
            answer="This action requires human review under the brand policy. Please contact an operator."
        d.setdefault("decision_log",[]).append({"at":now(),"intent":outcome,"action":d.get("action"),"source":d.get("ai_source","policy"),"pending":state.get("expected")})
        d["messages"].append(msg(answer))
        store.save_conversation(cid,conv["tenant_key"],conv["awb"],d)
        return {"messages":[{"text":answer}]}


@app.post("/api/eval/conversations/{conversation_id}/messages")
async def eval_message(conversation_id:str,payload:dict):
    if not ENABLE_EVAL: raise HTTPException(404,"Evaluation API disabled")
    if payload.get("text") is None: raise HTTPException(422,"text is required")
    return await process_message(conversation_id,payload["text"])


@app.post("/api/operations/conversations/{cid}/messages")
async def operations_message(cid:str,payload:dict,_operator=Depends(require_operator)):
    if payload.get("text") is None: raise HTTPException(422,"text required")
    return await process_message(cid,payload["text"],True)


reminder_lock=asyncio.Lock()

async def reminder_pass(tenant_filter=None):
    sent=escalated=0
    async with reminder_lock:
        for r in store.due_reminders(datetime.utcnow().isoformat()):
            if tenant_filter and r["tenant_key"]!=tenant_filter:continue
            async with action_locks[(r["tenant_key"],r["awb"])]:
                c=store.get_conversation_by_id(r["conversation_id"])
                if not c: store.complete_reminder(r["id"]);continue
                d=json.loads(c["data"])
                if d.get("closed") or d.get("responded") or d.get("opted_out") or store.get_setting(r["tenant_key"],"optout:"+r["awb"]) or store.is_takeover(r["tenant_key"],r["awb"]):
                    store.complete_reminder(r["id"]);continue
                if not d.get("reminder_sent"):
                    d["reminder_sent"]=True
                    d["messages"].append(msg(local(d.get("language","en"),"Reminder: we can help recover your delivery. Reply with your preferred delivery option.","डिलीवरी के लिए अपना पसंदीदा समय बताएं।","டெலிவரிக்கான விருப்பத்தை தெரிவிக்கவும்.","Delivery ke liye apna preferred slot batayein.")))
                    store.save_conversation(c["id"],c["tenant_key"],c["awb"],d);sent+=1
                store.send_reminder(r["id"])
        for r in store.due_escalations(datetime.utcnow().isoformat()):
            if tenant_filter and r["tenant_key"]!=tenant_filter:continue
            async with action_locks[(r["tenant_key"],r["awb"])]:
                c=store.get_conversation_by_id(r["conversation_id"])
                if c:
                    d=json.loads(c["data"])
                    if not (d.get("closed") or d.get("responded") or d.get("opted_out") or store.get_setting(r["tenant_key"],"optout:"+r["awb"])):
                        store.set_takeover(r["tenant_key"],r["awb"],True,"No response after one reminder");escalated+=1
                store.complete_reminder(r["id"])
    return {"chat_reminders_recorded":sent,"escalated":escalated}

async def _reminder_worker():
    while True:
        try: await reminder_pass()
        except Exception: pass
        await asyncio.sleep(30)

@app.post("/api/operations/reminders/run")
async def reminder_run(_operator=Depends(require_operator)):
    return await reminder_pass(_default_tenant())


@app.on_event("startup")
async def start_reminder_worker():
    asyncio.create_task(_reminder_worker())
    if os.getenv("ENABLE_BACKGROUND_POLL","false").lower()=="true" and os.getenv("TMS_API_KEY"):
        asyncio.create_task(periodic_poll())

async def periodic_poll():
    interval=max(5,int(os.getenv("POLL_INTERVAL_MINUTES","10")))
    while True:
        try:
            if not ndr_cache["running"]:await sync_ndr(True)
        except Exception: pass
        await asyncio.sleep(interval*60)


@app.post("/api/quality/offline")
async def quality_offline(_operator=Depends(require_operator)):
    report=ROOT/"docs"/"evaluation-results.json"
    if report.exists(): return json.loads(report.read_text(encoding="utf-8"))
    return {"mode":"offline","accuracy":None,"note":"Run scripts/evaluation_harness.py with the private pilot ZIP."}


@app.get("/api/quality/live")
async def live_report(_operator=Depends(require_operator)):
    return store.get_setting(_default_tenant(),"quality:live") or {"status":"not run"}

@app.post("/api/quality/live")
async def live_benchmark(payload:dict,_operator=Depends(require_operator)):
    write=payload.get("synthetic_write") is True
    if write and payload.get("confirm")!="CREATE ONE SYNTHETIC SHIPMENT":
        raise HTTPException(422,"Explicit synthetic benchmark confirmation required")
    report={"status":"completed","at":now(),"gemini":[],"tms":{},"synthetic_write":None}
    for text,expected in (("Please reschedule delivery tomorrow afternoon","reschedule"),("Please update my address","address"),("Switch to prepaid payment","payment")):
        result=await gemini.understand(text)
        report["gemini"].append({"expected":expected,"provider":result.get("source"),"matched":expected in result.get("intents",[]) if result.get("source")=="gemini" else None})
    try:
        client=default_client()
        page=await client.ndr_page(1,1)
        report["tms"]={"read":"passed","total":page.get("total")}
        if write:
            result=await client.create_ndr("CUSTOMER_NOT_REACHABLE","en","Quality benchmark synthetic")
            awb=result.get("awb") or (result.get("ndr") or {}).get("awb") or (result.get("shipment") or {}).get("awb")
            if not awb:raise ValueError("Synthetic AWB missing")
            ndr_cache["synced_at"]=None
            date=next(next_valid_date(x) for x in ("today","tomorrow","day after tomorrow") if next_valid_date(x))
            data={"date":date,"slot":"afternoon"}
            report["synthetic_write"]={"awb":awb,"state":"created","date":date,"slot":"afternoon"}
            store.set_setting(_default_tenant(),"quality:live",report)
            idem,done=_logical_action(_default_tenant(),awb,"reattempt",data)
            if not done:
                await client.reattempt(awb,date,"afternoon",idem)
                store.update_action_state(_default_tenant(),awb,"reattempt",data,"acknowledged")
            authoritative=await client.shipment(awb)
            matched=shipment_matches("reattempt",data,authoritative)
            report["synthetic_write"]["state"]="verified" if matched else "acknowledged_unverified"
            if matched:store.update_action_state(_default_tenant(),awb,"reattempt",data,"verified")
    except Exception as exc:
        report["status"]="partial"
        report["tms"]["error"]=type(exc).__name__
        if report["synthetic_write"]:report["synthetic_write"]["state"]="unknown_or_partial"
    store.set_setting(_default_tenant(),"quality:live",report)
    return report

@app.get("/api/operations/voice")
async def voice_status(_operator=Depends(require_operator)):
    old=store.get_setting(_default_tenant(),"voice:test") or {}
    return {"configured":voice.configured(),"last":old}

@app.post("/api/operations/voice")
async def voice_test(payload:dict,_operator=Depends(require_operator)):
    if payload.get("confirm")!="CALL MY AUTHORIZED TEST NUMBER":
        raise HTTPException(422,"Explicit consent to test call required")
    if not voice.configured():raise HTTPException(503,"Configure authorized Twilio test number and credentials")
    async with action_locks[(_default_tenant(),"voice-test")]:
        old=store.get_setting(_default_tenant(),"voice:test") or {}
        if old.get("at") and (datetime.now(timezone.utc)-datetime.fromisoformat(old["at"])).total_seconds()<600:
            raise HTTPException(409,"A test call was attempted recently; wait 10 minutes")
        record={"at":now(),"provider_status":"attempting"}
        store.set_setting(_default_tenant(),"voice:test",record)
        try:record.update(await voice.test_call())
        except Exception:
            record["provider_status"]="unknown_or_failed"
            store.set_setting(_default_tenant(),"voice:test",record)
            raise HTTPException(502,"Test call not confirmed; check provider account before retrying")
        store.set_setting(_default_tenant(),"voice:test",record)
        return record

@app.post("/api/operations/voice/refresh")
async def refresh_voice(_operator=Depends(require_operator)):
    old=store.get_setting(_default_tenant(),"voice:test") or {}
    if not old.get("call_sid"):raise HTTPException(409,"No provider call recorded")
    try:old.update(await voice.call_status(old["call_sid"]))
    except Exception:raise HTTPException(502,"Call status unavailable")
    store.set_setting(_default_tenant(),"voice:test",old)
    return old


dist=ROOT/"frontend"/"dist"
if dist.exists(): app.mount("/",StaticFiles(directory=dist,html=True),name="frontend")
