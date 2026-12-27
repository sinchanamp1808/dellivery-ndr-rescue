from datetime import datetime, timezone
from backend.intelligence import priority, recommendation, root_causes
from backend.state import StateStore
import backend.app as mod
from fastapi.testclient import TestClient

def test_risk_and_plan():
    now=datetime(2026,12,27,tzinfo=timezone.utc)
    a={"attempt_no":1,"reason_code":"CUSTOMER_NOT_REACHABLE"}
    b={"attempt_no":4,"reason_code":"ADDRESS_ISSUE","payment_mode":"COD","attempted_at":"2026-12-20T00:00:00Z"}
    assert priority(b,now)["score"]>priority(a,now)["score"]
    p=recommendation(b,{"allowed_actions":["reattempt"]})
    assert p["blocked"] and p["action"]=="address"
    assert p["graph"][-1]["depends_on"]==["write"]
    assert root_causes([a,b])

def test_policy_and_verified_cost(monkeypatch,tmp_path):
    store=StateStore(str(tmp_path/"ops.db"))
    monkeypatch.setattr(mod,"store",store)
    monkeypatch.setenv("TMS_API_KEY","mock-sandbox")
    monkeypatch.setenv("OPERATOR_PASSWORD","test-password")
    monkeypatch.delenv("OPERATOR_API_KEY",raising=False)
    c=TestClient(mod.app);h={"X-Operator-Key":"test-password"}
    p=c.post("/api/operations/policy",json={"brand":"Test","policy":{"reminder_minutes":60,"allowed_actions":["reattempt"]}},headers=h)
    assert p.status_code==200
    assert c.get("/api/operations/policy?brand=Test",headers=h).json()["policy"]["reminder_minutes"]==60
    assert store.get_setting("other","brand:test") is None
    tenant=mod._default_tenant()
    async def shipment(self,awb):return {"status":"pending"}
    monkeypatch.setattr(mod.TMSClient,"shipment",shipment)
    req={"awb":"TEST","actual_cost":12}
    assert c.post("/api/operations/verify-rescue",json=req,headers=h).status_code==409
    store.ledger_action("id",tenant,"TEST","reattempt","idem","verified",{"date":"2026-12-28"})
    assert c.post("/api/operations/verify-rescue",json=req,headers=h).status_code==409
    async def delivered(self,awb):return {"status":"delivered"}
    monkeypatch.setattr(mod.TMSClient,"shipment",delivered)
    for _ in range(2):
        assert c.post("/api/operations/verify-rescue",json=req,headers=h).status_code==200
    assert len(store.list_settings(tenant,"rescue:"))==1
    stats=c.get("/api/operations/intelligence",headers=h).json()
    assert stats["actual_cost_per_rescue"]==12
