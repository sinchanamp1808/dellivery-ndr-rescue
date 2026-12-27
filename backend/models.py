from pydantic import BaseModel
from typing import Optional


class EvalCreateRequest(BaseModel):
    awb: str
    tms_api_key: str


class EvalMessageRequest(BaseModel):
    text: str


class ReattemptRequest(BaseModel):
    date: str
    slot: str
    note: Optional[str] = None
