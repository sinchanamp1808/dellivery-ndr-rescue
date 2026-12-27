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
