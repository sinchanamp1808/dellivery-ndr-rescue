import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.agent import classify_outcome, extract_explicit_address


ACTION_EXPECTED = {
    "address_update": "Address correction",
    "reattempt": "Re-attempt",
    "prepaid": "Prepaid conversion",
    "rto": "RTO",
    "no_reply": "No response",
    "close_politely": "Politely close abusive",
    "redirect": "Off-topic redirection",
    "no_promise": "Reject refund or discount promises",
    "opt_out": "STOP opt-out",
}


def run(zip_path: str):
    with zipfile.ZipFile(zip_path) as z:
        lines = z.read("sample_conversations.jsonl").decode("utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.strip()]
    action_correct = 0
    address_lines = address_landmarks = address_pincodes = 0
    address_rows = 0
    failures = []
    languages = {}
    categories = {}
    for row in rows:
        text = " ".join(row.get("customer_turns", []))
        gold_action = row.get("gold", {}).get("action")
        predicted = classify_outcome(text)
        correct = predicted == ACTION_EXPECTED.get(gold_action)
        for group, label in ((languages,row.get("language","unknown")),(categories,gold_action)):
            count=group.setdefault(label,{"total":0,"correct":0})
            count["total"]+=1;count["correct"]+=int(correct)
        if correct:
            action_correct += 1
        else:
            failures.append({"conversation_id": row.get("conversation_id"),
                             "gold": gold_action, "predicted": predicted})
        if gold_action == "address_update":
            address_rows += 1
            parsed = extract_explicit_address(text)
            gold = row["gold"]
            if (parsed.get("address_line") and gold.get("line1") and
                (gold["line1"].lower() in parsed["address_line"].lower() or
                 parsed["address_line"].lower() in gold["line1"].lower())):
                address_lines += 1
            if parsed.get("landmark") and gold.get("landmark") and gold["landmark"].lower() in parsed["landmark"].lower():
                address_landmarks += 1
            if parsed.get("pincode") == gold.get("pincode"):
                address_pincodes += 1
    majority=max(categories,key=lambda k:categories[k]["total"]) if categories else None
    baseline_correct=categories[majority]["total"] if majority else 0
    return {
        "baseline":{"method":"Most frequent gold action (descriptive same-dataset reference, not deployment baseline)","action":majority,"correct":baseline_correct,"accuracy":round(baseline_correct/len(rows),4) if rows else None},
        "mode": "offline_deterministic",
        "conversations": len(rows),
        "action_correct": action_correct,
        "action_accuracy": round(action_correct / len(rows), 4) if rows else None,
        "address_rows": address_rows,
        "address_line_matches": address_lines,
        "landmark_matches": address_landmarks,
        "pincode_matches": address_pincodes,
        "gemini_live": "not run",
        "live_tms": "not run",
        "failure_count": len(failures),
        "failures": failures[:20],
        "languages": languages,
        "categories": categories,
        "method": "Supplied development dataset; concatenated customer turns; deterministic classification only; not held-out, live conversation, or TMS write-back accuracy.",
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: evaluation_harness.py <pilot-pack.zip>")
    print(json.dumps(run(sys.argv[1]), sort_keys=True))
