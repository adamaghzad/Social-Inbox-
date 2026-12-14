"""Internal stateless risk evaluator. The gateway remains the decision authority."""
import hmac
import os
from typing import Literal
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from ..services.engine import hard_risk

app = FastAPI(title='Social Inbox Risk Service', docs_url=None, redoc_url=None, openapi_url=None)

class Rule(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['keywords', 'vip', 'amount_gt'] = 'keywords'
    terms: list[str] = Field(default_factory=list, max_length=100)
    minimum: int = Field(ge=0, le=3)
    enabled: bool = True
    condition: str = Field(default='', max_length=500)
    @field_validator('terms')
    @classmethod
    def safe_terms(cls, value):
        if any(len(term) > 500 for term in value): raise ValueError('term too long')
        return value

class RiskRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(max_length=100000)
    rules: list[Rule] = Field(default_factory=list, max_length=200)
    vip: bool = False

@app.get('/health/live')
def live():
    return {'status': 'ok'}

@app.post('/v1/assess')
def assess(data: RiskRequest, authorization: str = Header(default='')):
    secret = os.getenv('RISK_SERVICE_TOKEN', '')
    if len(secret) < 32:
        raise HTTPException(503, 'Service not configured')
    if not hmac.compare_digest(authorization.encode(), ('Bearer ' + secret).encode()):
        raise HTTPException(401, 'Unauthorized')
    try:
        level, reasons = hard_risk(data.text, [rule.model_dump() for rule in data.rules], {'vip': data.vip})
    except (ValueError, IndexError, TypeError):
        raise HTTPException(422, 'Invalid risk rule') from None
    return {'contract_version': '1', 'level': level, 'reasons': reasons}
