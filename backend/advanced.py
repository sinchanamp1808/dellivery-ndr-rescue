"""Policy-bound multi-action planning, reconciliation and synthetic live probes."""
import re
from .agent import next_valid_date, valid_slots, extract_explicit_address

OUTCOMES={"reattempt":"Re-attempt","address":"Address correction","payment-mode":"Prepaid conversion","rto":"RTO","opt-out":"STOP opt-out"}

def compile_plan(text, city=""):
    """Compile explicit independent requests only. No implied or negated action."""
    t=text.lower()
    if re.search(r"\b(?:don't|do not|not|never|cancel|return|stop|unsubscribe|refund|discount)\b|नहीं|வேண்டாம்",t):
        # Ambiguous/negative combinations are handled by the normal conversational policy.
        return []
    actions=[]
    if re.search(r"\b(?:change|correct|update|new)\s+(?:my\s+)?address\b|पता बदल|முகவரி மாற்ற",t):
        p=extract_explicit_address(text)
        actions.append({"action":"address","payload":{"line1":p.get("address_line"),"landmark":p.get("landmark"),"city":p.get("city") or city,"pincode":p.get("pincode")}})
    if re.search(r"\b(?:switch|convert|change)\s+(?:to\s+)?prepaid\b|प्रीपेड|முன்பணம்",t):
        actions.append({"action":"payment-mode","payload":{"mode":"prepaid"}})
    if re.search(r"\b(?:deliver|reschedule|reattempt|re-attempt)\b|डिलीवरी|டெலிவரி",t):
        actions.append({"action":"reattempt","payload":{"date":next_valid_date(text),"slot":valid_slots(text)}})
    if len(actions)<2:return []
    return [dict(x,state="awaiting_consent",depends_on=[i-1] if i else []) for i,x in enumerate(actions)]

def missing_fields(plan):
    missing=[]
    for step in plan:
        if step["action"]=="address":
            p=step["payload"]
            missing += [k for k in ("line1","landmark","city","pincode") if not p.get(k)]
            if p.get("pincode") and not re.fullmatch(r"\d{6}",str(p["pincode"])):missing.append("valid pincode")
        if step["action"]=="reattempt":
            p=step["payload"]
            if not p.get("date") or not next_valid_date(p["date"]):missing.append("valid date")
            if p.get("slot") not in ("morning","afternoon","evening"):missing.append("slot")
    return missing

def shipment_matches(action,payload,s):
    if action=="reattempt":
        return all((s.get("next_attempt") or {}).get(k)==payload[k] for k in ("date","slot"))
    if action=="address":
        return all(str((s.get("address") or {}).get(k,""))==str(v) for k,v in payload.items())
    if action=="payment-mode":return str(s.get("payment_mode","")).lower()=="prepaid"
    if action=="opt-out":return s.get("opted_out") is True
    if action=="rto":return "rto" in str(s.get("status","")).lower()
    return False

def plan_summary(plan):
    return "; ".join(x["action"]+" ("+", ".join(str(v) for v in x["payload"].values() if v)+")" for x in plan)
