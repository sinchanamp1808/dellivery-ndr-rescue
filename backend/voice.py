"""Opt-in outbound test call adapter; never transmits shipment data or customer PII."""
import os
import re
import httpx

def configured():
    return (os.getenv("VOICE_PROVIDER","").lower()=="twilio"
            and bool(re.fullmatch(r"AC[0-9a-fA-F]{32}",os.getenv("TWILIO_ACCOUNT_SID","")))
            and bool(os.getenv("VOICE_API_KEY"))
            and all(re.fullmatch(r"\+[1-9]\d{7,14}",os.getenv(k,"")) for k in ("TWILIO_FROM_NUMBER","VOICE_TEST_NUMBER")))

async def test_call():
    if not configured():raise ValueError("Twilio test call not configured")
    sid=os.environ["TWILIO_ACCOUNT_SID"]
    # No shipment ID, customer name, address, conversation, or customer phone is provided.
    script="<Response><Say>Hello. This is a Rescue IQ authorized test call. Please use the delivery recovery chat to select a new delivery option. This is a test and does not change any shipment.</Say></Response>"
    async with httpx.AsyncClient(timeout=15) as client:
        r=await client.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
            auth=(sid,os.environ["VOICE_API_KEY"]),data={"From":os.environ["TWILIO_FROM_NUMBER"],"To":os.environ["VOICE_TEST_NUMBER"],"Twiml":script})
        r.raise_for_status(); v=r.json()
    return {"call_sid":v.get("sid"),"provider_status":v.get("status"),"note":"Provider accepted test request; not proof of answered or completed call."}

async def call_status(call_sid):
    if not configured() or not re.fullmatch(r"CA[0-9a-fA-F]{32}",call_sid):raise ValueError("Call lookup unavailable")
    sid=os.environ["TWILIO_ACCOUNT_SID"]
    async with httpx.AsyncClient(timeout=15) as client:
        r=await client.get(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls/{call_sid}.json",auth=(sid,os.environ["VOICE_API_KEY"]))
        r.raise_for_status(); v=r.json()
    return {"call_sid":v.get("sid"),"provider_status":v.get("status"),"duration":v.get("duration")}
