from fastapi.testclient import TestClient
from backend.app import app
from backend.agent import detect_language, intents, next_valid_date, valid_slots


client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "RESCUE IQ"}


def test_language_and_intents():
    assert detect_language("मेरा पता बदलना है") == "hi"
    assert detect_language("Delivery address மாற்ற") == "ta"
    assert "reschedule" in intents("please reschedule delivery")
    assert "stop" in intents("STOP communication")


def test_date_and_slot_validation():
    assert valid_slots("morning") == "morning"
    assert next_valid_date("2020-01-01") is None


def test_eval_contract_shape(monkeypatch):
    import backend.app as app_module

    async def shipment(self, awb):
        return {"awb": awb}

    async def ndr(self, awb):
        return {"awb": awb}

    monkeypatch.setattr(app_module.TMSClient, "shipment", shipment)
    monkeypatch.setattr(app_module.TMSClient, "ndr", ndr)
    async def understand(self, text):
        return {"source": "fallback", "intents": []}
    monkeypatch.setattr(app_module.gemini, "understand", understand.__get__(app_module.gemini))
    response = client.post("/api/eval/conversations", json={"awb": "AWB1", "tms_api_key": "not-a-real-key"})
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"conversation_id", "messages"}
    message = client.post(f"/api/eval/conversations/{body['conversation_id']}/messages",
                          json={"text": "hello"})
    assert message.status_code == 200
    assert set(message.json()) == {"messages"}


def test_abuse_and_stop_intents():
    assert "abuse" in intents("you are stupid")
    assert "stop" in intents("STOP all messages")


def test_policy_rejects_sunday_and_too_far():
    assert next_valid_date("2026-12-27") is None
    assert next_valid_date("2027-01-10") is None


def test_gemini_missing_key_is_offline(monkeypatch):
    import backend.gemini as gemini_module
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    import asyncio
    result = asyncio.run(gemini_module.GeminiProvider().understand("hello"))
    assert result["source"] == "offline"


def test_nine_outcome_categories():
    from backend.agent import classify_outcome
    cases = {
        "please reschedule tomorrow": "Re-attempt",
        "change my address": "Address correction",
        "convert to prepaid": "Prepaid conversion",
        "I want RTO": "RTO",
        "no response": "No response",
        "you are stupid": "Politely close abusive",
        "what is the weather": "Off-topic redirection",
        "give me refund": "Reject refund or discount promises",
        "STOP": "STOP opt-out",
    }
    for text, expected in cases.items():
        assert classify_outcome(text) == expected


def test_public_masking():
    from backend.app import _mask_public
    masked = _mask_public("call 9876543210 at test@example.com 110001")
    assert "[PHONE]" in masked and "[EMAIL]" in masked and "[PIN]" in masked


def test_persistent_logical_action_duplicate(tmp_path):
    from backend.state import StateStore
    db = StateStore(str(tmp_path / "state.db"))
    tenant, awb = "tenant", "AWB-X"
    idem = "fixed-idem"
    db.ledger_action("1", tenant, awb, "address", idem, "confirmed", {"pincode": "110001"})
    found = db.find_action(tenant, awb, "address", {"pincode": "110001"})
    assert found["idempotency_key"] == idem


def test_native_script_replies():
    from backend.agent import native_reply
    assert native_reply("hi", "clarify").startswith("कृ")
    assert "தயவு" in native_reply("ta", "clarify")


def test_lost_write_response_reconciles(monkeypatch):
    import asyncio
    import httpx
    from backend.tms import TMSClient

    class LostClient:
        def __init__(self, *args, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            pass
        async def request(self, *args, **kwargs):
            raise httpx.ReadTimeout("lost")

    monkeypatch.setattr("backend.tms.httpx.AsyncClient", LostClient)
    reconciled = []
    async def reconcile():
        reconciled.append(True)
        return {"awb": "AWB-X", "verified": True}
    result = asyncio.run(TMSClient("key").request("POST", "/write", {"a": 1},
                                                    "idem", reconcile=reconcile))
    assert result["verified"] and reconciled


def test_duplicate_logical_action_is_not_reexecuted(tmp_path):
    from backend.state import StateStore
    store = StateStore(str(tmp_path / "duplicate.db"))
    payload = {"date": "2026-12-28", "slot": "morning"}
    store.ledger_action("1", "tenant", "AWB", "reattempt", "idem", "verified", payload)
    found = store.find_action("tenant", "AWB", "reattempt", payload)
    assert found is not None
    assert found["state"] == "verified"


def test_address_parser_never_invents_fields():
    from backend.agent import parse_address
    parsed = parse_address("Please change the address; pincode 560038")
    assert parsed == {"pincode": "560038"}
    english = parse_address("house number 12, address line Shanti Road, landmark SBI ATM, city Bengaluru, pincode 560038")
    assert english["house_number"] == "12"
    assert "Shanti Road" in english["address_line"]
    assert english["city"] == "Bengaluru"


def test_relative_dates_and_slots():
    from backend.agent import next_valid_date, valid_slots
    assert next_valid_date("deliver tomorrow") is not None
    assert valid_slots("Kal shaam ko aana") == "evening"
    assert valid_slots("subah") == "morning"


def test_reschedule_follow_up_remembers_context(monkeypatch):
    import backend.app as app_module

    async def shipment(self, awb):
        return {"awb": awb}

    async def ndr(self, awb):
        return {"awb": awb}

    async def reattempt(self, awb, date, slot, idem):
        return {"awb": awb, "date": date, "slot": slot}

    async def understand(self, text):
        return {"source": "fallback", "intents": []}

    monkeypatch.setattr(app_module.TMSClient, "shipment", shipment)
    monkeypatch.setattr(app_module.TMSClient, "ndr", ndr)
    monkeypatch.setattr(app_module.TMSClient, "reattempt", reattempt)
    monkeypatch.setattr(app_module.gemini, "understand", understand.__get__(app_module.gemini))
    response = client.post("/api/eval/conversations",
                           json={"awb": "AWB-STATE", "tms_api_key": "test-key"})
    cid = response.json()["conversation_id"]
    first = client.post(f"/api/eval/conversations/{cid}/messages",
                        json={"text": "Please reschedule my delivery"})
    assert "Please provide" in first.json()["messages"][0]["text"]
    follow_up = client.post(f"/api/eval/conversations/{cid}/messages",
                            json={"text": "2026-12-28 afternoon"})
    assert "off-topic" not in follow_up.json()["messages"][0]["text"].lower()
    assert "Confirmed" in follow_up.json()["messages"][0]["text"]


def test_multilingual_address_samples():
    from backend.agent import parse_address
    cases = [
        "मकान संख्या 12 पता Main Road लैंडमार्क स्टेशन शहर मुंबई पिनकोड 400013",
        "ghar no 12 address line MG Road landmark station city Mumbai pincode 400013",
        "எண் 12 முகவரி MG Road அடையாளம் station நகரம் Chennai pin 600001",
    ]
    for text in cases:
        parsed = parse_address(text)
        assert parsed.get("pincode") in ("400013", "600001")
