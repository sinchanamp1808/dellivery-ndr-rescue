import json
import sqlite3
from pathlib import Path
import os
import hashlib
import base64
from cryptography.fernet import Fernet


class StateStore:
    def __init__(self, path: str = "rescue_iq.db"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self):
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        return con

    def _init(self):
        with self._connect() as con:
            con.executescript("""
            CREATE TABLE IF NOT EXISTS conversations (
              id TEXT PRIMARY KEY, tenant_key TEXT, awb TEXT, data TEXT, credential TEXT
            );
            CREATE TABLE IF NOT EXISTS action_ledger (
              id TEXT PRIMARY KEY, tenant_key TEXT, awb TEXT, action TEXT,
              idempotency_key TEXT, state TEXT, payload TEXT, result TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_action_ledger_key ON action_ledger(idempotency_key);
            CREATE TABLE IF NOT EXISTS reminders (
              id TEXT PRIMARY KEY, tenant_key TEXT, awb TEXT, conversation_id TEXT,
              due_at TEXT, state TEXT, attempts INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS outcomes (
              id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_key TEXT, awb TEXT,
              category TEXT, state TEXT, occurred_at TEXT
            );
            CREATE TABLE IF NOT EXISTS takeover (
              tenant_key TEXT, awb TEXT, active INTEGER, note TEXT,
              PRIMARY KEY(tenant_key,awb)
            );
            """)
            cols = {r["name"] for r in con.execute("PRAGMA table_info(conversations)").fetchall()}
            if "credential" not in cols:
                con.execute("ALTER TABLE conversations ADD COLUMN credential TEXT")

    @staticmethod
    def _fernet():
        secret = os.getenv("APP_SECRET", "local-development-secret")
        key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
        return Fernet(key)

    @classmethod
    def encrypt(cls, value: str) -> str:
        return cls._fernet().encrypt(value.encode()).decode()

    @classmethod
    def decrypt(cls, value: str) -> str:
        return cls._fernet().decrypt(value.encode()).decode()

    def save_conversation(self, conversation_id: str, tenant_key: str, awb: str, data: dict, credential: str | None = None):
        with self._connect() as con:
            existing = con.execute("SELECT credential FROM conversations WHERE id=?", (conversation_id,)).fetchone()
            encrypted = self.encrypt(credential) if credential else (existing["credential"] if existing else None)
            con.execute(
                """INSERT INTO conversations(id,tenant_key,awb,data,credential) VALUES(?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET tenant_key=excluded.tenant_key, awb=excluded.awb,
                   data=excluded.data, credential=COALESCE(excluded.credential,conversations.credential)""",
                (conversation_id, tenant_key, awb, json.dumps(data), encrypted),
            )

    def get_conversation(self, conversation_id: str, tenant_key: str):
        with self._connect() as con:
            row = con.execute(
                "SELECT * FROM conversations WHERE id=? AND tenant_key=?",
                (conversation_id, tenant_key),
            ).fetchone()
        return dict(row) if row else None

    def get_conversation_by_id(self, conversation_id: str):
        with self._connect() as con:
            row = con.execute(
                "SELECT * FROM conversations WHERE id=?", (conversation_id,)
            ).fetchone()
        return dict(row) if row else None

    def ledger_action(self, action_id: str, tenant_key: str, awb: str, action: str,
                      idempotency_key: str, state: str, payload: dict, result: dict | None = None):
        with self._connect() as con:
            con.execute(
                """INSERT OR REPLACE INTO action_ledger
                (id,tenant_key,awb,action,idempotency_key,state,payload,result) VALUES(?,?,?,?,?,?,?,?)""",
                (action_id, tenant_key, awb, action, idempotency_key, state,
                 json.dumps(payload), json.dumps(result or {})),
            )

    def find_action(self, tenant_key: str, awb: str, action: str, payload: dict):
        with self._connect() as con:
            rows = con.execute(
                "SELECT * FROM action_ledger WHERE tenant_key=? AND awb=? AND action=?",
                (tenant_key, awb, action),
            ).fetchall()
        wanted = json.dumps(payload, sort_keys=True)
        for row in rows:
            if row["payload"] and json.dumps(json.loads(row["payload"]), sort_keys=True) == wanted:
                return dict(row)
        return None

    def update_action_state(self, tenant_key: str, awb: str, action: str, payload: dict,
                            state: str, result: dict | None = None):
        action_row = self.find_action(tenant_key, awb, action, payload)
        if not action_row:
            return
        with self._connect() as con:
            con.execute(
                "UPDATE action_ledger SET state=?,result=? WHERE id=?",
                (state, json.dumps(result or {}), action_row["id"]),
            )

    def schedule_reminder(self, reminder_id: str, tenant_key: str, awb: str,
                          conversation_id: str, due_at: str):
        with self._connect() as con:
            con.execute(
                """INSERT OR IGNORE INTO reminders
                   (id,tenant_key,awb,conversation_id,due_at,state,attempts)
                   VALUES(?,?,?,?,?, 'pending',0)""",
                (reminder_id, tenant_key, awb, conversation_id, due_at),
            )

    def record_outcome(self, tenant_key: str, awb: str, category: str, state: str):
        with self._connect() as con:
            con.execute(
                "INSERT INTO outcomes(tenant_key,awb,category,state,occurred_at) VALUES(?,?,?,?,datetime('now'))",
                (tenant_key, awb, category, state),
            )

    def set_takeover(self, tenant_key: str, awb: str, active: bool, note: str = ""):
        with self._connect() as con:
            con.execute(
                """INSERT INTO takeover(tenant_key,awb,active,note) VALUES(?,?,?,?)
                   ON CONFLICT(tenant_key,awb) DO UPDATE SET active=excluded.active,note=excluded.note""",
                (tenant_key, awb, int(active), note),
            )

    def is_takeover(self, tenant_key: str, awb: str) -> bool:
        with self._connect() as con:
            row = con.execute(
                "SELECT active FROM takeover WHERE tenant_key=? AND awb=?",
                (tenant_key, awb),
            ).fetchone()
        return bool(row and row["active"])

    def metrics(self, tenant_key: str):
        with self._connect() as con:
            outcomes = con.execute(
                "SELECT category,state,COUNT(*) n FROM outcomes WHERE tenant_key=? GROUP BY category,state",
                (tenant_key,),
            ).fetchall()
            conversations = con.execute(
                "SELECT COUNT(*) n FROM conversations WHERE tenant_key=?", (tenant_key,)
            ).fetchone()["n"]
        return {"conversations": conversations,
                "outcomes": [dict(row) for row in outcomes]}

    def list_conversations(self, tenant_key: str):
        with self._connect() as con:
            rows = con.execute(
                "SELECT id,awb,data FROM conversations WHERE tenant_key=?", (tenant_key,)
            ).fetchall()
        return [{"id": row["id"], "awb": row["awb"], "data": json.loads(row["data"])} for row in rows]

    def due_reminders(self, now: str):
        with self._connect() as con:
            rows = con.execute(
                "SELECT * FROM reminders WHERE state='pending' AND due_at<=?", (now,)
            ).fetchall()
        return [dict(row) for row in rows]

    def complete_reminder(self, reminder_id: str):
        with self._connect() as con:
            con.execute(
                "UPDATE reminders SET state='escalated' WHERE id=?",
                (reminder_id,),
            )

    def send_reminder(self, reminder_id: str):
        with self._connect() as con:
            con.execute(
                "UPDATE reminders SET state='reminder_sent',attempts=1,due_at=datetime('now','+30 minutes') WHERE id=? AND state='pending'",
                (reminder_id,),
            )

    def due_escalations(self, now: str):
        with self._connect() as con:
            rows = con.execute(
                "SELECT * FROM reminders WHERE state='reminder_sent' AND due_at<=?", (now,)
            ).fetchall()
        return [dict(row) for row in rows]
