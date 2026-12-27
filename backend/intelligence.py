"""Explainable operational decision support. Scores are heuristics, not calibrated probabilities."""
from datetime import datetime, timezone
from collections import Counter, defaultdict

ACTIONS = ("reattempt", "address", "payment-mode", "rto")
DEFAULT_POLICY = {"tone":"friendly", "language":"auto", "reminder_minutes":30,
                  "allowed_actions":list(ACTIONS), "rto_cost":175, "message_cost":1, "human_cost":15}


def priority(row, now=None):
    now = now or datetime.now(timezone.utc)
    reason = str(row.get("reason_code") or "").upper()
    try: attempts=max(1,int(row.get("attempt_no") or 1))
    except (TypeError,ValueError): attempts=1
    try:
        ts=datetime.fromisoformat(str(row.get("attempted_at") or "").replace("Z","+00:00"))
        if ts.tzinfo is None: ts=ts.replace(tzinfo=timezone.utc)
        age=max(0,(now-ts).total_seconds()/3600)
    except (ValueError,TypeError): age=0
    evidence=[{"factor":"Delivery attempts","detail":str(attempts),"points":min(40,attempts*10)},
              {"factor":"Elapsed hours","detail":str(round(age,1)),"points":min(25,int(age/4))}]
    weight=20 if any(x in reason for x in ("REFUSED","NOT_ORDERED","ADDRESS")) else 10
    evidence.append({"factor":"Exception reason","detail":reason or "Unknown","points":weight})
    if str(row.get("payment_mode","")).lower()=="cod": evidence.append({"factor":"Cash on delivery","detail":"Payment coordination required","points":10})
    score=min(100,sum(e["points"] for e in evidence))
    return {"score":score,"band":"High" if score>=65 else "Medium" if score>=35 else "Low","evidence":evidence}


def recommendation(row, policy=None):
    p={**DEFAULT_POLICY,**(policy or {})}
    reason=str(row.get("reason_code","")).upper()
    if "ADDRESS" in reason:
        action, title, script = "address","Correct delivery address","Please confirm the correct address, landmark and six-digit pincode."
    elif "COD" in reason or "PAYMENT" in reason:
        action,title,script="payment-mode","Offer payment or new slot","Would you prefer to pay online or choose a new delivery slot?"
    elif "REFUSED" in reason or "NOT_ORDERED" in reason:
        action,title,script="rto","Clarify refusal","Would you like to receive this order or return it? We will act only after confirmation."
    else:
        action,title,script="reattempt","Offer next delivery slot","What date and morning, afternoon or evening slot works for you?"
    blocked=action not in p["allowed_actions"]
    if blocked: title="Human review required";script="This request requires an operator. Please confirm the preferred resolution."
    graph=[{"id":"contact","label":"Check contact permissions and contact customer","depends_on":[]},{"id":"intent","label":"Confirm customer intent","depends_on":["contact"]}]
    if action=="address": graph.append({"id":"validate","label":"Validate address and pincode serviceability","depends_on":["intent"]})
    if action=="reattempt": graph.append({"id":"validate","label":"Validate date and slot","depends_on":["intent"]})
    graph.append({"id":"consent","label":"Confirm precise action and brand policy","depends_on":["validate" if any(n["id"]=="validate" for n in graph) else "intent"]})
    graph.extend([{"id":"write","label":"Idempotent TMS write-back","depends_on":["consent"]},{"id":"verify","label":"Read back authoritative TMS state","depends_on":["write"]}])
    return {"action":action,"title":title,"script":script,"blocked":blocked,"graph":graph,
            "strategies":[{"name":"Automated chat","scenario_cost":p["message_cost"],"constraint":"Customer response and consent required"},
                          {"name":"Human-assisted recovery","scenario_cost":p["human_cost"]+p["message_cost"],"constraint":"Operator review and availability required"},
                          {"name":"Return to origin","scenario_cost":p["rto_cost"],"constraint":"Only after customer refusal or authorized escalation"}],
            "priority":priority(row),"evidence":{"reason":reason or "Unknown","brand":row.get("brand"),"attempts":row.get("attempt_no")}}


def root_causes(rows):
    reason_counts=Counter(str(r.get("reason_code") or "Unknown") for r in rows)
    regional=defaultdict(Counter)
    for r in rows: regional[str(r.get("region") or "Unspecified")][str(r.get("reason_code") or "Unknown")]+=1
    tips={"ADDRESS":"Validate addresses and serviceable pincodes before dispatch; collect a landmark.",
          "COD":"Offer optional prepaid conversion and remind customers to prepare payment.",
          "REFUSED":"Confirm customer intent before rescheduling; investigate product/order mismatch.",
          "NOT_ORDERED":"Confirm order identity and consent; investigate unauthorized orders.",
          "REACHABLE":"Offer flexible slots and one consent-respecting reminder.",
          "FUTURE":"Collect preferred delivery windows before dispatch."}
    insights=[]
    for reason,count in reason_counts.most_common(6):
        tip=next((v for k,v in tips.items() if k in reason.upper()),"Review exception details and confirm the next recovery action.")
        insights.append({"reason":reason,"count":count,"share_pct":round(100*count/len(rows),1),"recommendation":tip})
    return {"root_causes":insights,"regions":[{"region":region,"count":sum(counts.values()),"top_reason":counts.most_common(1)[0][0]} for region,counts in sorted(regional.items(),key=lambda x:sum(x[1].values()),reverse=True)]}
