"""Internal, stateless spam shadow evaluator. It never authorizes delivery."""
import hmac
import os
from typing import Literal
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from ..services.engine import spam_check

app = FastAPI(title='Social Inbox Spam Service', docs_url=None, redoc_url=None, openapi_url=None)

class SpamRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(max_length=500000)
    sender: str = Field(max_length=254)
    headers: dict[str, str] = Field(default_factory=dict, max_length=100)
    blocked: list[str] = Field(default_factory=list, max_length=5000)
    allowed: list[str] = Field(default_factory=list, max_length=5000)
    unsafe: bool = False
    ml_score: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)

    @field_validator('headers')
    @classmethod
    def bounded_headers(cls, value):
        if any(len(k) > 200 or len(v) > 2000 for k, v in value.items()):
            raise ValueError('header too long')
        return value

    @field_validator('blocked', 'allowed')
    @classmethod
    def bounded_entries(cls, value):
        if any(len(item) > 254 for item in value):
            raise ValueError('list entry too long')
        return value

@app.get('/health/live')
def live():
    return {'status': 'ok'}

@app.post('/v1/check')
def check(data: SpamRequest, authorization: str = Header(default='')):
    token = os.getenv('SPAM_SERVICE_TOKEN', '')
    if len(token) < 32:
        raise HTTPException(503, 'Service not configured')
    if not hmac.compare_digest(authorization.encode(), ('Bearer ' + token).encode()):
        raise HTTPException(401, 'Unauthorized')
    result = spam_check(data.text, data.sender, {'headers':data.headers}, data.blocked, data.allowed, data.unsafe, data.ml_score)
    return {'contract_version':'1', 'score':result.score, 'verdict':result.verdict, 'reply_allowed':result.reply_allowed}
