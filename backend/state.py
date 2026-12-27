import json
import sqlite3
from pathlib import Path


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
              id TEXT PRIMARY KEY, tenant_key TEXT, awb TEXT, data TEXT
            );
            CREATE TABLE IF NOT EXISTS action_ledger (
              id TEXT PRIMARY KEY, tenant_key TEXT, awb TEXT, action TEXT,
              idempotency_key TEXT, state TEXT, payload TEXT, result TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_action_ledger_key ON action_ledger(idempotency_key);
            """)

    def save_conversation(self, conversation_id: str, tenant_key: str, awb: str, data: dict):
        with self._connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO conversations(id,tenant_key,awb,data) VALUES(?,?,?,?)",
                (conversation_id, tenant_key, awb, json.dumps(data)),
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
