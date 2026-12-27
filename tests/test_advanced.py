from fastapi.testclient import TestClient
from backend.state import StateStore
from backend.agent import next_valid_date
from backend.advanced import compile_plan,shipment_matches
import backend.app as mod

def setup(monkeypatch,tmp_path):
    monkeypatch.setattr(mod,"store",StateStore(str(tmp_path/"advanced.db")))
    monkeypatch.setenv("TMS_API_KEY","mock-sandbox")
    monkeypatch.setenv("OPERATOR_PASSWORD","test-password")
    monkeypatch.delenv("OPERATOR_API_KEY",raising=False)
    return TestClient(mod.app),{"X-Operator-Key":"test-password"}

def test_compiler():
    date=next(x for x in (next_valid_date("today"),next_valid_date("tomorrow"),next_valid_date("day after tomorrow")) if x)
    p=compile_plan(f"Please switch to prepaid and deliver {date} afternoon")
    assert [x["action"] for x in p]==["payment-mode","reattempt"]
    assert p[1]["depends_on"]==[0]
    assert not compile_plan("Do not switch to prepaid and deliver tomorrow afternoon")
    assert shipment_matches("payment-mode",{},{"payment_mode":"prepaid"})

def test_partial_plan_retry(monkeypatch,tmp_path):
    c,h=setup(monkeypatch,tmp_path)
    state={"awb":"MULTI","payment_mode":"cod","address":{"city":"Mumbai"}}
    writes=[];attempts=[]
    async def shipment(self,awb):return dict(state)
    async def ndr(self,awb):return {"reason_code":"COD_NOT_READY","customer":{"language":"en"}}
    async def payment(self,awb,idem):writes.append("payment");state["payment_mode"]="prepaid";return state
    async def reattempt(self,awb,date,slot,idem):
        attempts.append(idem)
        if len(attempts)==1:raise RuntimeError("simulated provider outage")
        writes.append("reattempt");state["next_attempt"]={"date":date,"slot":slot};return state
    async def understand(text):return {"source":"fallback","intents":[]}
    for name,fn in (("shipment",shipment),("ndr",ndr),("payment",payment),("reattempt",reattempt)):
        monkeypatch.setattr(mod.TMSClient,name,fn)
    monkeypatch.setattr(mod.gemini,"understand",understand)
    cid=c.post("/api/operations/conversations",json={"awb":"MULTI"},headers=h).json()["conversation_id"]
    root="/api/operations/conversations/"+cid
    date=next(x for x in (next_valid_date("today"),next_valid_date("tomorrow"),next_valid_date("day after tomorrow")) if x)
    def send(text):return c.post(root+"/messages",json={"text":text},headers=h).json()["messages"][0]["text"]
    assert "confirm both" in send(f"Please switch to prepaid and deliver {date} afternoon").lower()
    assert not writes
    assert "partial" in send("YES").lower()
    assert writes==["payment"]
    assert "acknowledged" in send("YES")
    assert writes==["payment","reattempt"]
    assert attempts[0]==attempts[1]
    assert [x["state"] for x in c.get(root,headers=h).json()["multi_plan"]]==["completed","completed"]

def test_live_benchmark_and_voice_guard(monkeypatch,tmp_path):
    c,h=setup(monkeypatch,tmp_path)
    async def understand(text):
        return {"source":"gemini","intents":["reschedule","address","payment"]}
    async def page(self,*args):return {"total":2000,"data":[]}
    monkeypatch.setattr(mod.gemini,"understand",understand)
    monkeypatch.setattr(mod.TMSClient,"ndr_page",page)
    assert c.post("/api/quality/live",json={"synthetic_write":True},headers=h).status_code==422
    result=c.post("/api/quality/live",json={},headers=h).json()
    assert result["tms"]["read"]=="passed" and all(v["matched"] for v in result["gemini"])
    assert c.get("/api/quality/live",headers=h).json()==result
    assert c.post("/api/operations/voice",json={},headers=h).status_code==422
    monkeypatch.delenv("TWILIO_ACCOUNT_SID",raising=False)
    assert c.post("/api/operations/voice",json={"confirm":"CALL MY AUTHORIZED TEST NUMBER"},headers=h).status_code==503
    assert c.post("/api/operations/reminders/run",headers=h).status_code==200
