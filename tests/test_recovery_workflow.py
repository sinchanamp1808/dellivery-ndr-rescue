import backend.app as mod
from fastapi.testclient import TestClient
from backend.state import StateStore
from backend.agent import next_valid_date


def test_integrated_operator_flow(monkeypatch,tmp_path):
    monkeypatch.setattr(mod,"store",StateStore(str(tmp_path/"test.db")))
    monkeypatch.setenv("TMS_API_KEY","mock-sandbox")
    monkeypatch.setenv("OPERATOR_PASSWORD","test-password")
    monkeypatch.delenv("OPERATOR_API_KEY",raising=False)
    writes=[]
    state={"awb":"TEST","address":{"city":"Mumbai"}}
    async def shipment(self,awb):return dict(state)
    async def ndr(self,awb):return {"reason_code":"CUSTOMER_NOT_REACHABLE","customer":{"language":"en"}}
    async def understand(self,text):return {"source":"fallback","intents":[]}
    async def reattempt(self,awb,date,slot,idem):
        writes.append(("reattempt",idem));state["next_attempt"]={"date":date,"slot":slot};return state
    async def payment(self,awb,idem):
        writes.append(("payment",idem));state["payment_mode"]="prepaid";return state
    async def optout(self,awb,idem):
        writes.append(("stop",idem));state["opted_out"]=True;return state
    for name,fn in (("shipment",shipment),("ndr",ndr),("reattempt",reattempt),("payment",payment),("opt_out",optout)):
        monkeypatch.setattr(mod.TMSClient,name,fn)
    monkeypatch.setattr(mod.gemini,"understand",understand.__get__(mod.gemini))
    c=TestClient(mod.app);h={"X-Operator-Key":"test-password"}
    assert c.get("/api/operations/session").status_code==401
    assert c.get("/api/operations/session",headers=h).status_code==200
    create=c.post("/api/operations/conversations",json={"awb":"TEST"},headers=h).json()
    cid=create["conversation_id"];path=f"/api/operations/conversations/{cid}/messages"
    assert c.post("/api/eval/conversations/"+cid+"/messages",json={"text":"STOP"}).status_code==404
    c.post("/api/operations/takeover",json={"awb":"TEST","active":True},headers=h)
    answer=c.post(path,json={"text":"Please deliver tomorrow afternoon"},headers=h).json()["messages"][0]["text"]
    assert "paused" in answer and not writes
    assert c.post(f"/api/operations/conversations/{cid}/operator-message",json={"text":"Hello, how can I help?"},headers=h).status_code==200
    c.post("/api/operations/takeover",json={"awb":"TEST","active":False},headers=h)
    date=next_valid_date("tomorrow") or next_valid_date("day after tomorrow")
    text=f"Please deliver {date} afternoon"
    assert "Confirmed" in c.post(path,json={"text":text},headers=h).json()["messages"][0]["text"]
    c.post(path,json={"text":text},headers=h)
    assert len(writes)==1
    c.post(path,json={"text":"Can I switch to prepaid?"},headers=h)
    assert "Confirmed" in c.post(path,json={"text":"Yes, correct"},headers=h).json()["messages"][0]["text"]
    c.post("/api/operations/takeover",json={"awb":"TEST","active":True},headers=h)
    c.post(path,json={"text":"STOP"},headers=h)
    assert state["opted_out"] is True
    assert len(writes)==3
    assert c.get(f"/api/operations/conversations/{cid}",headers=h).json()["closed"]
